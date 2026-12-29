# Where calibration results are kept.
#
#   calibration_saved.cfg     Klipper options (rotation_distance, pid_*, z_offset ...). Included after overrides.cfg, so it
#                             wins. SAVE_CONFIG cannot be used here: Klipper refuses it for options that live in an included
#                             file, which is where this printer keeps them.
#   variables.cfg             pressure advance and retraction, in the per-material table START_PRINT reads
#   calibration_history.json  when each wizard last finished and what it found
#
# Every write goes to a temporary file first, is read back, and leaves a dated .bak copy of the old file.
import configparser, json, os, re, shutil, time

HEADER = """# Written by the calibration wizards (klipper_extras/cal_wizard). Included after overrides.cfg, so these values win.
# To go back to the value in overrides.cfg, delete the line here and restart Klipper. CAL_WIZARD UNDO=1 restores the previous file.
"""
KEEP_BACKUPS = 10


def write_atomic(path, text, check=None):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        if check is not None:
            check(tmp)
    except Exception:
        os.unlink(tmp)
        raise
    if os.path.exists(path):
        shutil.copy2(path, backup_name(path))
        for old in backups(path)[:-KEEP_BACKUPS]:
            os.unlink(old)
    os.replace(tmp, path)


def backup_name(path):
    stamp = time.strftime('%Y%m%d-%H%M%S')
    name, n = '%s.bak-%s' % (path, stamp), 0
    while os.path.exists(name):
        n += 1
        name = '%s.bak-%s-%02d' % (path, stamp, n)
    return name


def backups(path):
    folder, base = os.path.split(path)
    return sorted(os.path.join(folder, f) for f in os.listdir(folder or '.') if f.startswith(base + '.bak-'))


class SavedConfig:
    def __init__(self, path):
        self.path = path

    def _parse(self, path):
        cp = configparser.RawConfigParser(strict=False, inline_comment_prefixes=('#', ';'))
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                cp.read_file(f)
        return cp

    def read(self):
        cp = self._parse(self.path)
        return {s: dict(cp.items(s)) for s in cp.sections()}

    def update(self, changes):
        # changes: [(section, option, value)]
        data = self.read()
        # the marker tells the module that this file really is included from printer.cfg
        data.setdefault('cal_wizard', {})['saved_file'] = '1'
        for section, option, value in changes:
            value = str(value)
            if '\n' in value or not re.match(r'^[\w .\-]+$', section) or not re.match(r'^\w+$', option):
                raise ValueError("refusing to save [%s] %s: %r" % (section, option, value))
            data.setdefault(section, {})[option.lower()] = value
        lines = [HEADER]
        for section in sorted(data, key=lambda s: (s != 'cal_wizard', s)):
            lines.append('[%s]' % section)
            lines += ['%s: %s' % kv for kv in sorted(data[section].items())]
            lines.append('')

        def check(tmp):
            cp = self._parse(tmp)
            if {s: dict(cp.items(s)) for s in cp.sections()} != data:
                raise ValueError("saved file did not read back correctly")
        write_atomic(self.path, '\n'.join(lines), check)

    def undo(self):
        # Returns the restored backup name, or None. The replaced file is dropped, so repeated undo walks further back.
        old = backups(self.path)
        if not old:
            return None
        os.replace(old[-1], self.path)
        return os.path.basename(old[-1])


class MaterialTable:
    """One number in variable_material_parameters of variables.cfg; comments and layout are left alone."""
    def __init__(self, path):
        self.path = path

    def _find(self, text, material, option):
        start = text.find('variable_material_parameters')
        if start < 0:
            raise ValueError("variable_material_parameters not found in %s" % self.path)
        block = re.compile(r"'%s'\s*:\s*\{(.*?)\}" % re.escape(material), re.S).search(text, start)
        if block is None:
            raise ValueError("material %s is not in %s" % (material, self.path))
        m = re.compile(r"('%s'\s*:\s*)([-\d.]+)([ \t]*,?)([^\n]*)" % re.escape(option)).search(text, block.start(1), block.end(1))
        if m is None:
            raise ValueError("%s has no %s in %s" % (material, option, self.path))
        return m

    def get(self, material, option):
        with open(self.path, encoding='utf-8') as f:
            return float(self._find(f.read(), material, option).group(2))

    def set(self, material, option, value, digits=4):
        with open(self.path, encoding='utf-8', newline='') as f:
            text = f.read()
        m = self._find(text, material, option)
        note = ' # %s wizard (was %s)' % (time.strftime('%Y-%m-%d'), m.group(2))
        end = m.end()
        if text[end - 1:end] == '\r':
            end -= 1
        new = text[:m.start()] + m.group(1) + '%.*f' % (digits, value) + m.group(3).rstrip() + note + text[end:]

        def check(tmp):
            got = MaterialTable(tmp).get(material, option)
            if abs(got - value) > 10 ** -digits:
                raise ValueError("%s did not read back correctly" % option)
        # keep the file's own line endings
        write_atomic(self.path, new.replace('\r\n', '\n'), check)


class History:
    def __init__(self, path):
        self.path, self.data = path, {}
        try:
            with open(path, encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                self.data = {k: v for k, v in loaded.items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass

    def record(self, name, summary):
        self.data = dict(self.data)
        self.data[name] = {'time': int(time.time()), 'summary': summary}
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=1, sort_keys=True)
        os.replace(tmp, self.path)
