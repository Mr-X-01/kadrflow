import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from kadrflow import whisper_cpp as cpp


class NativeSpeechTest(unittest.TestCase):
    def test_tokens_preserve_cyrillic_word_boundaries_and_offsets(self):
        data={'transcription':[{'offsets':{'from':0,'to':2000},'text':'Привет мир', 'tokens':[
            {'text':'[_BEG_]','offsets':{'from':0,'to':10}},
            {'text':' При','offsets':{'from':0,'to':400}},
            {'text':'вет','offsets':{'from':400,'to':800}},
            {'text':' мир','offsets':{'from':1000,'to':1800}}]}]}
        result=cpp.parse_result(data,offset=300,duration=2)
        self.assertEqual([w['word'] for w in result[0]['words']],['Привет','мир'])
        self.assertEqual(result[0]['words'][1]['start'],301)
        self.assertEqual(result[0]['words'][0]['end'],300.8)

    def test_missing_token_times_use_bounded_segment_timing(self):
        result=cpp.parse_result({'transcription':[{'offsets':{'from':0,'to':2000},'text':'one two'}]},duration=2)
        self.assertEqual(len(result[0]['words']),2)
        self.assertEqual(result[0]['words'][-1]['end'],2)

    def test_gpu_failure_retries_cpu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prefix=root/'out';commands=[]
            def invoke(command,*args):
                commands.append(command)
                if len(commands)==1:return 1
                prefix.with_suffix('.json').write_text(json.dumps({'result':{'language':'en'},'transcription':[]}))
                return 0
            with mock.patch.object(cpp,'binaries',return_value=[(root/'gpu.exe',False),(root/'cpu.exe',True)]),mock.patch.object(cpp,'_invoke',side_effect=invoke):
                result,device=cpp._run(root/'audio.wav',root/'model.bin',prefix,'en',3)
            self.assertEqual(device,'cpu')
            self.assertNotIn('-ng',commands[0]);self.assertIn('-ng',commands[1])
