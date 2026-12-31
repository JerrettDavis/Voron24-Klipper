"""The CAN watchdog against a fake `ip`: python -m unittest tools/test_can0_watch.py"""
import os, shutil, subprocess, sys, tempfile, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'system', 'can0-watch.sh')


@unittest.skipIf(sys.platform == 'win32', 'needs a POSIX shell')
class Watch(unittest.TestCase):
    def run_with(self, state):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        log = os.path.join(d, 'log')
        with open(os.path.join(d, 'ip'), 'w') as f:
            answer = 'exit 1' if state is None else "echo 'can state %s restart-ms 0'" % state
            f.write('#!/bin/sh\ncase "$*" in "-d link show can0") %s ;; *) echo "$*" >> %s ;; esac\n' % (answer, log))
        os.chmod(os.path.join(d, 'ip'), 0o755)
        subprocess.run(['sh', SCRIPT], env={'PATH': d + os.pathsep + os.environ['PATH']}, check=True, capture_output=True)
        return open(log).read().split('\n')[:-1] if os.path.exists(log) else []

    def test_a_working_bus_or_a_missing_adapter_is_left_alone(self):
        for state in ('ERROR-ACTIVE', 'ERROR-WARNING', 'ERROR-PASSIVE', None):
            self.assertEqual(self.run_with(state), [], state)

    def test_a_stopped_or_bus_off_interface_is_set_up_again(self):
        for state in ('STOPPED', 'BUS-OFF'):
            self.assertEqual(self.run_with(state), ['link set can0 down', 'link set can0 type can bitrate 1000000',
                                                    'link set can0 txqueuelen 1024', 'link set can0 up'], state)


if __name__ == '__main__':
    unittest.main()
