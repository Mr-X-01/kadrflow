import ctypes
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from fastapi import HTTPException

from kadrflow import compute, models, render, settings, transcribe


class ModelManagerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for module, attribute, value in ((models, 'ROOT', self.root/'models'),
                                         (models, 'WHISPER_LOCAL_DIR', ''),
                                         (settings, 'SETTINGS_FILE', self.root/'settings.json')):
            patch = mock.patch.object(module, attribute, value)
            patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch.dict('os.environ', {}, clear=False)
        patch.start(); self.addCleanup(patch.stop)
        import os
        os.environ.pop('KADRFLOW_WHISPER', None)

    def test_select_downloaded_model_without_changing_source(self):
        folder = models.ROOT/'tiny'; folder.mkdir(parents=True)
        (folder/'model.bin').write_bytes(b'0'*(1024*1024+1))
        (folder/'config.json').write_text('{}'); (folder/'tokenizer.json').write_text('{}')
        with mock.patch('kadrflow.db.list_projects', return_value=[]):
            result = models.select(models.ModelIn(name='tiny'))
        self.assertEqual(result['selected'], 'tiny')
        self.assertEqual(models.reference(), str(folder))
        with self.assertRaises(HTTPException): models.select(models.ModelIn(name='../private'))

    def test_missing_model_cannot_be_selected(self):
        with mock.patch('kadrflow.db.list_projects', return_value=[]), mock.patch.object(models, 'cached', return_value=False):
            with self.assertRaises(HTTPException): models.select(models.ModelIn(name='medium'))

    def test_download_is_queued_and_unknown_names_rejected(self):
        with mock.patch.object(models._POOL, 'submit') as submit:
            models._STATE.clear()
            models.download(models.ModelIn(name='tiny'))
            models.download(models.ModelIn(name='tiny'))
            submit.assert_called_once()
        with self.assertRaises(HTTPException): models.download(models.ModelIn(name='untrusted/repo'))
        models._STATE.clear()


class ComputeTest(unittest.TestCase):
    def test_windows_job_has_hard_cap_and_can_be_disabled(self):
        kernel = SimpleNamespace(**{name: mock.Mock(return_value=1) for name in (
            'CreateJobObjectW','SetInformationJobObject','AssignProcessToJobObject','GetCurrentProcess','CloseHandle')})
        snapshots=[]
        kernel.SetInformationJobObject.side_effect=lambda handle, cls, ptr, size: snapshots.append(tuple(ctypes.cast(ptr,ctypes.POINTER(ctypes.c_uint32*2)).contents)) or 1
        with mock.patch.object(compute.sys, 'platform', 'win32'), mock.patch.object(compute.ctypes, 'WinDLL', return_value=kernel, create=True), \
             mock.patch.object(compute, '_JOB', None), mock.patch.object(compute, '_STATUS', {}), mock.patch.object(compute, '_CAP', 100):
            self.assertTrue(compute.apply_cpu(40)['enforced'])
            self.assertFalse(compute.apply_cpu(100)['enforced'])
        self.assertEqual(snapshots, [(5, 4000), (0, 10000)])

    def test_gpu_preference_changes_encoder_order(self):
        with mock.patch.object(render.sys, 'platform', 'win32'), \
             mock.patch.object(render, '_HW_CACHE', {'encoders':'h264_nvenc h264_qsv'}), \
             mock.patch.object(render, '_hw_works', return_value=True), \
             mock.patch.object(settings, 'get', return_value={'gpu_preference':'integrated'}):
            self.assertEqual(render._find_hw_encoder(), 'h264_qsv')


class SpokenLanguageTest(unittest.TestCase):
    def test_cuda_inference_failure_retries_cpu(self):
        gpu=SimpleNamespace(_vc_device='cuda')
        cpu=SimpleNamespace(_vc_device='cpu')
        expected=([{'text':'speech'}],SimpleNamespace(language='en'))
        with mock.patch.object(transcribe,'_consume',side_effect=[RuntimeError('cuDNN CUDA unavailable'),expected]) as consume, \
             mock.patch('faster_whisper.WhisperModel',return_value=cpu):
            result=transcribe._transcribe_span(gpu,Path('audio.wav'),'en',0,10,None)
        self.assertEqual(result,expected)
        self.assertIs(gpu._vc_cpu_fallback,cpu)
        self.assertIs(consume.call_args.args[0],cpu)
    def test_detection_uses_two_bounded_speech_excerpts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'audio.wav'
            with wave.open(str(path),'wb') as out:
                out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000)
                out.writeframes(np.zeros(16000*130,dtype='<i2').tobytes())
            model = mock.Mock()
            model.detect_language.side_effect=[('en',.65,[]),('ru',.99,[])]
            self.assertEqual(transcribe._detect_spoken_language(model,path,130),('ru',.99))
            self.assertEqual(model.detect_language.call_count,2)
            self.assertTrue(all(call.kwargs['vad_filter'] for call in model.detect_language.call_args_list))
            self.assertTrue(all(len(call.kwargs['audio'])<=16000*60 for call in model.detect_language.call_args_list))

    def test_wrong_script_is_detected_without_rejecting_short_names(self):
        self.assertTrue(transcribe._wrong_script([{'text':'This is a full English sentence instead of Russian speech'}],'ru'))
        self.assertFalse(transcribe._wrong_script([{'text':'Разговор про YouTube и AI'}],'ru'))
        self.assertNotIn('Русская',transcribe._asr_prompt('en'))
