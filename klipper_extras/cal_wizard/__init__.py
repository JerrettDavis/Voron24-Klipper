# Calibration wizards for Klipper. One state machine drives KlipperScreen, Mainsail prompts, the Mini12864 and the console.
#
# A wizard is a generator (motion.py, filament.py, mmu.py). It runs moves and reads sensors itself, and yields a question
# only for what no sensor can tell. Each answer is its own short G-code command, so nothing blocks while a person decides.
#
#   CAL_WIZARD                       show the current step, or the list
#   CAL_WIZARD START=extruder        start one (GUIDED=1: offer the next one afterwards, PROMPT=1: show Mainsail dialogs)
#   CAL_WIZARD ANSWER=good           answer a choice (SEQ=n makes a late double tap harmless)
#   CAL_WIZARD VALUE=98.4            answer a number; ADJUST=-0.5 changes the proposed one, ANSWER=ok accepts it
#   CAL_WIZARD CANCEL=1              stop, switch off what the wizard switched on, keep the old values
#   CAL_WIZARD UNDO=1                put back the previous calibration_saved.cfg
#
# The webhook cal_wizard/stop works while a move is running; everything else waits its turn in the G-code queue.
import logging, os

from . import store
from .runtime import Runtime, Stopped
from . import motion, filament, mmu

# the order a new machine should be set up in; each one relies on the ones before it
ORDER = motion.SETUP + filament.SETUP[:1] + mmu.SETUP + filament.SETUP[1:]
ALL = ORDER + motion.EXTRA     # EXTRA is not part of the guided run
# the 3D guide of a wizard has its name, except here
CLIPS = {'extruder': 'extruder_measure', 'wheels': 'wheels_out'}


class CalWizard:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        folder = os.path.dirname(os.path.abspath(self.printer.get_start_args()['config_file']))
        self.included = bool(config.getint('saved_file', 0))
        self.saved = store.SavedConfig(os.path.join(folder, 'calibration_saved.cfg'))
        self.materials = store.MaterialTable(os.path.join(folder, config.get('materials_file', 'variables.cfg')))
        self.history = store.History(os.path.join(folder, 'calibration_history.json'))
        self.skip_gates = config.getintlist('skip_gates', ())
        self.wizards = {w.name: w for w in ALL}
        self.shadowed = []
        self.printer.register_event_handler('klippy:ready', self._ready)
        self.seq, self.step, self.run, self.gen, self.current = 0, None, None, None, None
        self.guided = self.prompts = self.stop_flag = self.restart_needed = False
        self.capture = None
        self.layer_print = None     # print in which first_layer last saved, see motion.py
        self.snap = {}
        self.gcode.register_output_handler(self._output)
        self.printer.lookup_object('webhooks').register_endpoint('cal_wizard/stop', self._handle_stop)
        self.gcode.register_command('CAL_WIZARD', self.cmd_CAL_WIZARD, desc=self.cmd_CAL_WIZARD_help)
        self._publish('idle')

    def _ready(self):
        # saved options that a later include overrides, so the saved value is not what Klipper uses. Checked only now:
        # Happy Hare takes the extruder's options out of the config for a moment while it loads
        used = self.printer.lookup_object('configfile').get_status(self.reactor.monotonic())['config']
        if self.included:
            self.shadowed = ['[%s] %s' % (section, option) for section, options in self.saved.read().items()
                             for option, value in options.items() if str(used.get(section, {}).get(option)).strip() != value.strip()]
        self._publish('idle')

    # ---- state shown to the outside -----------------------------------------
    def _publish(self, state, **kw):
        # always a new dict: Klipper finds changes by comparing with the one it sent last
        self.seq += 1
        w = self.current
        snap = {'state': state, 'seq': self.seq, 'name': w.name if w else '', 'title': w.title if w else '',
                'text': '', 'detail': '', 'progress': None, 'choices': [], 'number': None, 'rows': [], 'image': '', 'clip': None,
                'guided': self.guided, 'stopping': False, 'restart_needed': self.restart_needed,
                'warning': self._warning()}
        snap.update(kw)
        if snap['clip'] is None:
            snap['clip'] = CLIPS.get(w.name, w.name) if w and state in ('ask', 'busy') else ''
        self.snap = snap
        if state != 'busy':
            self.catalog = [{'name': x.name, 'title': x.title, 'group': x.group, 'about': x.about, 'minutes': x.minutes,
                             'clip': CLIPS.get(x.name, x.name),
                             'done': self.history.data.get(x.name, {}).get('time', 0),
                             'summary': self.history.data.get(x.name, {}).get('summary', '')} for x in ALL]

    def _warning(self):
        if not self.included:
            return "Results cannot be saved: calibration_saved.cfg is not included from printer.cfg"
        if self.shadowed:
            return "Overridden by a later include, not in use: " + ', '.join(self.shadowed)
        return ''

    def progress(self, detail, fraction=None):
        self.snap = dict(self.snap, detail=detail, progress=fraction, seq=self.seq)

    def get_status(self, eventtime):
        return dict(self.snap, wizards=self.catalog)

    def _output(self, msg):
        if self.capture is not None:
            self.capture.extend(line[3:] if line.startswith('// ') else line for line in msg.split('\n'))

    # ---- stop ----------------------------------------------------------------
    def _handle_stop(self, web_request):
        active = self.gen is not None
        if active:
            self.stop_flag = True
            self.snap = dict(self.snap, stopping=True)
            # runs now if a question is showing, or after the current move if one is running
            self.reactor.register_callback(lambda et: self._stop_when_idle())
        web_request.send({'stopping': active})

    def _stop_when_idle(self):
        gen = self.gen
        with self.gcode.get_mutex():
            if self.gen is gen and gen is not None and self.stop_flag:
                self._finish('cancelled', "Stopped. Nothing was changed after the last save.")

    # ---- commands --------------------------------------------------------------
    cmd_CAL_WIZARD_help = "Calibration wizards: START= ANSWER= VALUE= ADJUST= CANCEL=1 UNDO=1"

    def cmd_CAL_WIZARD(self, gcmd):
        if gcmd.get_int('CANCEL', 0):
            if self.gen is None:
                self._dismiss()
            else:
                self._finish('cancelled', "Stopped. Nothing was changed after the last save.")
            return
        if gcmd.get_int('UNDO', 0):
            return self._undo(gcmd)
        name = gcmd.get('START', None)
        if name is not None:
            return self._start(gcmd, name.lower())
        answer, value = gcmd.get('ANSWER', None), gcmd.get_float('VALUE', None)
        adjust = gcmd.get_float('ADJUST', None)
        if answer is None and value is None and adjust is None:
            return self._show(gcmd)
        seq = gcmd.get_int('SEQ', None)
        if seq is not None and seq != self.seq:
            return      # a tap meant for a step that has already gone
        if self.gen is None:
            if self.snap['state'] in ('done', 'error', 'cancelled') and answer is not None:
                return self._after(gcmd, answer.lower())
            raise gcmd.error("No calibration wizard is waiting for an answer")
        self._answer(gcmd, answer, value, adjust)

    def _undo(self, gcmd):
        if self.gen is not None:
            raise gcmd.error("Finish or cancel the running wizard first")
        name = self.saved.undo()
        if name is None:
            raise gcmd.error("There is no earlier calibration_saved.cfg to go back to")
        self.restart_needed = True
        self._publish('idle')
        gcmd.respond_info("Restored %s. RESTART to use it." % name)

    def _show(self, gcmd):
        if self.gen is not None or self.snap['state'] in ('done', 'error', 'cancelled'):
            return self._announce()
        lines = ["Calibration wizards, in setup order. Start one with CAL_WIZARD START=<name>"]
        for w in self.catalog:
            lines.append("%s %-16s %s%s" % ('*' if w['done'] else ' ', w['name'], w['title'],
                                            ' (%s)' % w['summary'] if w['summary'] else ''))
        gcmd.respond_info('\n'.join(lines))

    def _start(self, gcmd, name):
        guided = bool(gcmd.get_int('GUIDED', 0))
        if name == 'setup':
            guided, name = True, self._next_undone()
        if name not in self.wizards:
            raise gcmd.error("Unknown wizard '%s'. CAL_WIZARD lists them" % name)
        if self.gen is not None:
            raise gcmd.error("'%s' is still running. Finish it or CAL_WIZARD CANCEL=1" % self.current.title)
        wiz = self.wizards[name]
        self._check_idle(gcmd, wiz)
        self.guided, self.prompts = guided, bool(gcmd.get_int('PROMPT', int(self.prompts and guided)))
        self.current, self.stop_flag = wiz, False
        self.run = Runtime(self, gcmd)
        self.gen = wiz.func(self.run)
        self._advance(None)

    def _next_undone(self, after=None):
        names = [w.name for w in ORDER]
        if after in names:
            names = names[names.index(after) + 1:]
        for n in names:
            if not self.history.data.get(n):
                return n
        return ORDER[0].name if after is None else None

    def _printing(self):
        stats = self.printer.lookup_object('print_stats').get_status(self.reactor.monotonic())
        return stats['state'] in ('printing', 'paused')

    def _check_idle(self, gcmd, wiz):
        if not wiz.while_printing and self._printing():
            raise gcmd.error("Calibration is not possible while a print is active")

    def _answer(self, gcmd, answer, value, adjust):
        step = self.step
        # a print started from the queue while a question was showing
        try:
            self._check_idle(gcmd, self.current)
        except self.printer.command_error as e:
            self._finish('error', str(e))
            raise
        number = step.get('number')
        if number is not None:
            if adjust is not None:
                value = round(number['value'] + adjust, 6)
                number = dict(number, value=min(number['max'], max(number['min'], value)))
                self.step = dict(step, number=number)
                self._publish('ask', **self.step)
                return self._announce()
            if value is None and answer is not None and answer.lower() == 'ok':
                value = number['value']
            if value is not None:
                if not number['min'] <= value <= number['max']:
                    raise gcmd.error("%g is outside %g to %g %s" % (value, number['min'], number['max'], number['unit']))
                return self._advance(value)
        ids = [c['id'] for c in step.get('choices', ())]
        if answer is None or answer.lower() not in ids:
            raise gcmd.error("Expected %s" % ("VALUE=<number>" if number is not None else "ANSWER=" + ' | '.join(ids)))
        self._advance(answer.lower())

    def _advance(self, reply):
        self.step = None
        self._publish('busy', text=self.current.title, detail='Working...')
        if self.prompts:
            self.gcode.respond_raw('// action:prompt_end')
        try:
            self.run.check()
            step = self.gen.send(reply)
            # Stop pressed during the last move of this part
            self.run.check()
        except StopIteration as e:
            if e.value is None:
                return self._finish('cancelled', "Nothing was saved, the old values are still in use.")
            summary, rows = e.value
            self.history.record(self.current.name, summary)
            return self._finish('done', summary or 'Finished', rows)
        except Stopped:
            return self._finish('cancelled', "Stopped. Nothing was changed after the last save.")
        except self.printer.command_error as e:
            return self._finish('error', str(e))
        except Exception as e:
            logging.exception("cal_wizard: %s failed", self.current.name)
            return self._finish('error', "Internal error: %s. Details are in klippy.log" % e)
        self.step = step
        self._publish('ask', **step)
        self._announce()

    def _finish(self, state, text, rows=()):
        gen, run = self.gen, self.run
        self.gen = self.run = self.step = None
        self.stop_flag = False
        if gen is not None:
            gen.close()
        problems = run.clean_up() if run is not None else []
        if problems:
            state, text = 'error', text + "\nClean-up problem, check the printer: " + '; '.join(problems)
        choices = []
        following = self._next_undone(self.current.name) if self.guided and state != 'error' else None
        if self.restart_needed and state == 'done' and not self._printing():
            # later steps rely on the new value. The history is on disk, so the guided setup goes on where it was
            text += "\nKlipper uses this after a restart." + (" Then press Guided setup to go on." if following else '')
            choices.append({'id': 'restart', 'label': 'Restart Klipper now', 'style': 'primary'})
        elif following:
            choices.append({'id': 'next', 'label': 'Next: ' + self.wizards[following].title, 'style': 'primary'})
        choices.append({'id': 'again', 'label': 'Run it again', 'style': ''})
        choices.append({'id': 'close', 'label': 'Close', 'style': ''})
        self._publish(state, text=text, rows=list(rows), choices=choices)
        self._announce()

    def _after(self, gcmd, answer):
        name = self.current.name
        if answer == 'again':
            following = name
        elif answer == 'next':
            following = self._next_undone(name)
        elif answer == 'close':
            return self._dismiss()
        elif answer == 'restart' and not self._printing():
            self._dismiss()
            return self.gcode.run_script_from_command('RESTART')
        else:
            raise gcmd.error("Expected ANSWER=next | again | restart | close")
        if following is None:
            return self._dismiss()
        params = {'GUIDED': str(int(self.guided)), 'PROMPT': str(int(self.prompts))}
        self._start(self.gcode.create_gcode_command('CAL_WIZARD', 'CAL_WIZARD', params), following)

    def _dismiss(self):
        self.current, self.guided = None, False
        if self.prompts:
            self.gcode.respond_raw('// action:prompt_end')
        self.prompts = False
        self._publish('idle')

    # ---- console and Mainsail ----------------------------------------------------
    def _announce(self):
        s = self.snap
        lines = ["[%s] %s" % (s['title'], s['text'])]
        lines += ["  %s: %s%s" % (r['name'], r['value'], {'warn': '  (check)', 'bad': '  (PROBLEM)'}.get(r['state'], ''))
                  for r in s['rows']]
        if s['number']:
            n = s['number']
            lines.append("Answer: CAL_WIZARD VALUE=%g   (%g to %g %s)" % (n['value'], n['min'], n['max'], n['unit']))
        if s['choices']:
            lines.append("Answer: " + ', '.join("ANSWER=%s (%s)" % (c['id'], c['label']) for c in s['choices']))
        self.gcode.respond_info('\n'.join(lines))
        if self.prompts:
            self._prompt(s)

    def _prompt(self, s):
        def out(x):
            self.gcode.respond_raw('// action:prompt_' + x.replace('\n', ' '))
        styles = {'primary': 'primary', 'slow': 'info', 'fast': 'warning', 'good': 'primary', 'stop': 'error'}

        def button(kind, label, command, style):
            # | separates the fields
            out('%s %s|%s|%s' % (kind, label.replace('|', '/'), command, styles.get(style, 'secondary')))
        out('begin ' + s['title'])
        out('text ' + s['text'])
        for r in s['rows']:
            out('text %s: %s' % (r['name'], r['value']))
        n = s['number']
        if n:
            out('text Value: %g %s' % (n['value'], n['unit']))
            out('button_group_start')
            for d in (-10 * n['step'], -n['step'], n['step'], 10 * n['step']):
                button('button', '%+g' % d, 'CAL_WIZARD ADJUST=%g SEQ=%d' % (d, s['seq']), '')
            out('button_group_end')
            button('button', 'Use %g %s' % (n['value'], n['unit']), 'CAL_WIZARD ANSWER=ok SEQ=%d' % s['seq'], 'primary')
        for c in s['choices']:
            button('button', c['label'], 'CAL_WIZARD ANSWER=%s SEQ=%d' % (c['id'], s['seq']), c['style'])
        if s['state'] == 'ask':
            button('footer_button', 'Stop', 'CAL_WIZARD CANCEL=1', 'stop')
        out('show')


def load_config(config):
    return CalWizard(config)
