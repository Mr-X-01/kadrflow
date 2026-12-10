"""Actual FFmpeg roundtrip: split layout, silent ad, resumption and watermark."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from kadrflow import composition as c, utils


def video(path, color, duration, audio=False):
    args = ['-f', 'lavfi', '-i', f'color=c={color}:s=320x568:r=30:d={duration}']
    if audio:
        args += ['-f', 'lavfi', '-i', f'sine=frequency=440:duration={duration}']
    c.encode(args + ['-t', str(duration)], path)


class CompositionTests(unittest.TestCase):
    def test_audio_only_file_can_be_uploaded_as_music(self):
        import asyncio, io, wave
        from fastapi import UploadFile
        from kadrflow import main
        raw=io.BytesIO()
        with wave.open(raw,'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000)
            out.writeframes(b'\0\0'*32000)
        with TemporaryDirectory() as tmp, patch.object(c,'ASSETS',Path(tmp)):
            result=asyncio.run(main.upload_composition(kind='music',file=UploadFile(filename='music.wav',file=io.BytesIO(raw.getvalue()))))
            self.assertTrue(result['id'].endswith('.m4a'))
            self.assertTrue(utils.audio_tracks(c.asset(result['id'])))
    def test_speed_keeps_audio_and_changes_duration(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'speed.mp4'
            video(path, 'red', 3, True)
            c.retime(path, 1.5)
            info = utils.probe(path)
            self.assertTrue(info['has_audio'])
            self.assertAlmostEqual(info['duration'], 2, delta=.2)

    def test_speed_and_ad_are_reflected_in_srt(self):
        from kadrflow import pipeline
        clip = {'start': 10, 'end': 16, 'words': [
            {'start': 10, 'end': 11, 'word': 'До'},
            {'start': 14, 'end': 15, 'word': 'После'}],
            'settings': {'speed': 1.5, 'rendered_spans': [],
                         'composition_info': {'ad_at': 3, 'ad_duration': 3}}}
        srt = pipeline.clip_srt(clip)
        self.assertIn('00:00:04,667', srt)
        self.assertIn('После', srt)

    def test_split50_and_pip_keep_canvas_and_audio(self):
        with TemporaryDirectory() as tmp, patch.object(c, 'ASSETS', Path(tmp)):
            root = Path(tmp)
            game = root / ('e'*32 + '.mp4')
            video(game, 'blue', 2, False)
            for layout in ('split50', 'pip'):
                out = root / (layout + '.mp4')
                video(out, 'red', 2, True)
                c.apply(out, {'game': game.name, 'game_layout': layout}, canvas=(320, 568))
                info = utils.probe(out)
                self.assertEqual((info['width'], info['height']), (320, 568))
                self.assertTrue(info['has_audio'])
                self.assertAlmostEqual(info['duration'], 2, delta=.2)

    def test_music_ducking_reduces_music_during_speech(self):
        import wave
        import numpy as np
        sr = 16000
        with TemporaryDirectory() as tmp, patch.object(c, 'ASSETS', Path(tmp)):
            root = Path(tmp)
            times = np.arange(sr * 4) / sr
            def wav(path, samples):
                with wave.open(str(path), 'wb') as out:
                    out.setnchannels(1); out.setsampwidth(2); out.setframerate(sr)
                    out.writeframes((samples * 32767).astype('<i2').tobytes())
            speech = root / 'speech.wav'
            wav(speech, .3 * np.sin(2*np.pi*400*times) * ((times >= 1) & (times < 3)))
            music_wav = root / 'music.wav'
            wav(music_wav, .3 * np.sin(2*np.pi*1200*times))
            music = root / ('f'*32 + '.m4a')
            utils.run([c.ffmpeg(), '-y', '-v', 'error', '-i', str(music_wav), '-c:a', 'aac', str(music)])
            levels = []
            for ducking in (False, True):
                out = root / f'mix{ducking}.mp4'
                proc = utils.run([c.ffmpeg(), '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=160x240:r=20:d=4',
                                 '-i', str(speech), '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(out)])
                self.assertEqual(proc.returncode, 0, proc.stderr)
                c.apply(out, {'music': music.name, 'music_volume': .5, 'music_ducking': ducking})
                info = utils.probe(out)
                self.assertAlmostEqual(info['duration'], 4, delta=.2)
                signal = utils.read_audio_mono(out)[int(sr*1.5):int(sr*2.5)]
                spectrum = np.abs(np.fft.rfft(signal))
                freq = np.fft.rfftfreq(len(signal), 1/sr)
                levels.append(float(spectrum[(freq > 1150) & (freq < 1250)].sum()))
            self.assertLess(levels[1], levels[0] * .8)

    def test_varied_segments_are_stable_and_stay_inside_gameplay(self):
        segments=[c.choose_game_segment(30,180,40,i) for i in range(10)]
        self.assertEqual(len({round(start,3) for start,_ in segments}),10)
        self.assertEqual(segments[0],(100,40))
        self.assertEqual(segments[3],c.choose_game_segment(30,180,40,3))
        for start,length in segments:
            self.assertGreaterEqual(start,30)
            self.assertLessEqual(start+length,210)
        self.assertEqual(c.choose_game_segment(30,180,40,9,False),(30,180))

    def test_youtube_import_uses_middle_of_source(self):
        from kadrflow import main, downloader
        with TemporaryDirectory() as tmp, patch.object(c, 'ASSETS', Path(tmp)), \
                patch.object(downloader, 'probe', return_value={'duration': 1200}), \
                patch.object(downloader, 'download_section') as download:
            def fake_download(url, directory, start, end, **kwargs):
                path=directory/'game.mp4';path.write_bytes(b'test');return path
            download.side_effect=fake_download
            result=main.import_game(main.GameImportIn(video_id='abcdefghijk'))
            self.assertEqual(download.call_args.args[2:4],(510.,690.))
            self.assertTrue(c.asset(result['id']).is_file())

    def test_asset_paths_cannot_escape_library(self):
        for name in ('../../private.mp4', '/tmp/file.mp4', 'a.mp4'):
            with self.assertRaises(ValueError):
                c.asset(name)

    def test_combined_render_both_positions(self):
        with TemporaryDirectory() as tmp, patch.object(c, 'ASSETS', Path(tmp)):
            root=Path(tmp)
            game=root/('a'*32+'.mp4'); ad=root/('b'*32+'.mp4'); logo=root/('c'*32+'.png')
            def video(path, color, duration, audio=False):
                args=['-f','lavfi','-i',f'color=c={color}:s=320x568:r=30:d={duration}']
                if audio:
                    args+=['-f','lavfi','-i',f'sine=frequency=440:duration={duration}']
                c.encode(args+['-t',str(duration)],path)
            video(game,'blue',1); video(ad,'green',1)
            Image.new('RGBA',(100,50),(255,0,0,170)).save(logo)
            def pixel(path,t,x,y):
                import subprocess
                data=subprocess.check_output([c.ffmpeg(),'-v','error','-ss',str(t),'-i',str(path),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
                i=(y*320+x)*3
                return tuple(data[i:i+3])
            for position in ('top','bottom'):
                out=root/(position+'.mp4');video(out,'black',4,True)
                report=c.apply(out,{'game':game.name,'ad':ad.name,'logo':logo.name,'game_position':position})
                info=utils.probe(out)
                self.assertAlmostEqual(info['duration'],5,delta=.15)
                self.assertTrue(info['has_audio'])
                self.assertEqual(report['ad_at'],2)
                # Green advertisement at the insertion; blue game returns afterwards.
                r,g,b=pixel(out,2.5,160,284)
                self.assertGreater(g,r+40);self.assertGreater(g,b+40)
                y=100 if position=='top' else 450
                r,g,b=pixel(out,4.5,160,y)
                self.assertGreater(b,r+80)
