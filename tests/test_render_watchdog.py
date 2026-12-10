import io
import unittest
from unittest import mock

from kadrflow import render


class RenderWatchdogTest(unittest.TestCase):
    def test_advancing_progress_resets_timeout_without_callback(self):
        proc = mock.Mock()
        proc.stdout = io.StringIO("out_time_us=0\nout_time_us=1000000\nout_time_us=1000000\n")
        proc.stderr = io.StringIO("")
        proc.poll.return_value = 0
        proc.returncode = 0
        with mock.patch.object(render.subprocess, "Popen", return_value=proc), mock.patch.object(render.threading, "Timer") as timer:
            code, _, error = render._run_encode(["ffmpeg"], 10, None)
        self.assertEqual(code, 0)
        self.assertIsNone(error)
        self.assertEqual(timer.call_count, 3)  # initial timer + two advances

    def test_callback_failure_stops_child(self):
        proc = mock.Mock()
        proc.stdout = io.StringIO("out_time_us=1000000\n")
        proc.stderr = io.StringIO("")
        proc.poll.return_value = None
        with mock.patch.object(render.subprocess, "Popen", return_value=proc), mock.patch.object(render.threading, "Timer"):
            with self.assertRaises(RuntimeError):
                render._run_encode(["ffmpeg"], 10, mock.Mock(side_effect=RuntimeError("cancel")))
        proc.kill.assert_called_once()
        proc.wait.assert_called_once()
