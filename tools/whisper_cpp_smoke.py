"""Run the actual native CLI against the upstream JFK sample before packaging."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from kadrflow import whisper_cpp, utils

sample=ROOT/'build'/'whisper-source'/'samples'/'jfk.wav'
info={'duration':utils.media_duration(sample)}
result=whisper_cpp.transcribe(sample,'small',info['duration'])
text=' '.join(segment['text'] for segment in result['segments']).lower()
assert 'country' in text or 'fellow' in text, text
assert result['language'] == 'en', result['language']
assert any(segment['words'] for segment in result['segments']), result
assert all(0 <= word['start'] < word['end'] <= info['duration']+.1
           for segment in result['segments'] for word in segment['words']), result
print({'engine':result['engine'],'segments':len(result['segments']),'quality':result['quality']})
