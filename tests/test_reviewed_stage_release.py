from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import reviewed_stage_release as m


class ReviewedReleaseTests(unittest.TestCase):
    def fixture(self, root):
        ep = 'S03E10'; post = root / 'post'
        for name in ['jobs', 'handoffs', 'reports', 'incoming', 'final', 'cache']:
            (post / name).mkdir(parents=True)
        (root / '.kwjd/artifacts').mkdir(parents=True)
        (root / 'input').mkdir(); (root / 'input/S03E10.mp4').write_bytes(b'original')
        master = post / 'incoming/S03E10.clean-master.mov'; master.write_bytes(b'master')
        final = post / 'final/S03E10.final-1080p60.mkv'; final.write_bytes(b'final')
        digest = lambda b: hashlib.sha256(b).hexdigest()
        report = dict(episode=ep, master_sha256=digest(b'master'), sha256=digest(b'final'), bytes=5,
                      master_duration=1, decoded_pcm_sha256='f'*64, audio_source_sample_rate=48000,
                      audio_sample_rate=48000)
        (post / 'reports/S03E10.json').write_text(json.dumps(report))
        (post / 'jobs/S03E10.json').write_text(json.dumps(dict(state='READY', master_sha256=report['master_sha256'])))
        (post / 'handoffs/S03E10.cloud-final.json').write_text(json.dumps(dict(server_quality_checked=True, sha256=report['sha256'], quality_evidence_sha256='a'*64)))
        (root / '.kwjd/artifacts/S03E10.linux.json').write_text(json.dumps(dict(episode=ep, role='linux', artifacts=[dict(relative='incoming/S03E10.clean-master.mov', fingerprint=dict(bytes=6, sha256=report['master_sha256']))])))
        area = post / 'reports/S03E10-reviewed-stage-release-v1'; area.mkdir()
        recovery = area / 'original-mix.flac'; recovery.write_bytes(b'lossless original mix')
        quality = dict(final_sha256=report['sha256'], quality_sha256='a'*64)
        return master, final, recovery, quality

    def mocks(self, quality):
        stack = ExitStack()
        stack.enter_context(patch.object(m, 'enabled', return_value=True))
        stack.enter_context(patch.object(m, 'verify_quality', return_value=quality))
        stack.enter_context(patch.object(m, 'validate_episode', return_value=True))
        stack.enter_context(patch.object(m, 'decoded_pcm_hash', return_value='f'*64))
        stack.enter_context(patch.object(m, 'probe', return_value={'streams': [dict(codec_type='audio', codec_name='flac', sample_rate='48000', bits_per_raw_sample='24')]}))
        return stack

    def test_without_windows_receipt_release_only_master_preserving_final_mix_and_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); master, final, recovery, quality = self.fixture(root)
            registry = root / '.kwjd/artifacts/S03E10.linux.json'; before = registry.read_bytes()
            with self.mocks(quality):
                result = m.release(root, 'S03E10')
                self.assertEqual(result['state'], 'RELEASED_AFTER_ACTUAL_QC')
                self.assertEqual(m.release(root, 'S03E10')['state'], result['state'])
            self.assertFalse(master.exists()); self.assertEqual(final.read_bytes(), b'final')
            self.assertEqual(recovery.read_bytes(), b'lossless original mix')
            self.assertEqual(registry.read_bytes(), before)
            self.assertFalse((root / 'post/receipts').exists())

    def test_active_job_or_explicit_hold_never_releases_master(self):
        for kind in ['active', 'hold']:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory); master, _, _, quality = self.fixture(root)
                if kind == 'active':
                    (root / 'post/jobs/S03E10.json').write_text('{"state":"ENHANCING"}')
                else:
                    (root / 'post/handoffs/S03E10.cleanup-hold.json').write_text('{"active":true}')
                with self.mocks(quality):
                    self.assertTrue(m.release(root, 'S03E10')['state'].startswith('WAIT_'))
                self.assertTrue(master.exists())

    def test_bad_actual_qc_source_final_master_or_pcm_retains_all_media(self):
        for kind in ['qc', 'source', 'final', 'master', 'pcm', 'hardlink']:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory); master, final, recovery, quality = self.fixture(root)
                with self.mocks(quality) as stack:
                    if kind == 'qc': stack.enter_context(patch.object(m, 'verify_quality', side_effect=ValueError('not actual QC')))
                    if kind == 'source': stack.enter_context(patch.object(m, 'validate_episode', return_value=False))
                    if kind == 'final': final.write_bytes(b'changed final')
                    if kind == 'master': master.write_bytes(b'replacement')
                    if kind == 'pcm': stack.enter_context(patch.object(m, 'decoded_pcm_hash', return_value='0'*64))
                    if kind == 'hardlink': os.link(master, root / 'other-master-link')
                    with self.assertRaises(ValueError): m.release(root, 'S03E10')
                self.assertTrue(master.exists()); self.assertTrue(final.exists()); self.assertTrue(recovery.exists())

    def test_recovery_extracts_lossless_stream_before_master_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); master, final, recovery, quality = self.fixture(root); recovery.unlink()
            def extract(command, **kwargs):
                self.assertEqual(command[command.index('-c:a')+1], 'copy')
                self.assertNotIn('-ar', command)
                self.assertTrue(master.exists())
                Path(command[-1]).write_bytes(b'recovered mix')
            with self.mocks(quality), patch.object(m.subprocess, 'run', side_effect=extract), patch.object(m, 'check_space'):
                m.release(root, 'S03E10')
            self.assertEqual(recovery.read_bytes(), b'recovered mix'); self.assertTrue(final.exists())

    def test_interrupted_verified_release_resumes_and_replacement_is_never_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); master, _, recovery, quality = self.fixture(root)
            ledger = recovery.parent / 'release.json'
            with self.mocks(quality):
                m.release(root, 'S03E10')
                d = json.loads(ledger.read_text()); d['state'] = 'VERIFIED_RELEASE_INTENT'; ledger.write_text(json.dumps(d))
                self.assertEqual(m.release(root, 'S03E10')['state'], 'RELEASED_AFTER_ACTUAL_QC')
                master.write_bytes(b'new replacement')
                with self.assertRaises(ValueError): m.release(root, 'S03E10')
            self.assertEqual(master.read_bytes(), b'new replacement')




class RecoveryStorageTests(unittest.TestCase):
    def test_explicit_archive_is_separate_from_report_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'.kwjd').mkdir();cache=root/'volume/cache';cache.mkdir(parents=True)
            archive=cache.parent/'native25-original-mixes-v1'
            (root/'.kwjd/storage.json').write_text(json.dumps(dict(schema_version=1,areas=dict(cache=str(cache),audio_recovery=str(archive)))))
            self.assertEqual(m.recovery_directory(root,'S03E12',root/'post/reports'),archive/'S03E12')
            self.assertFalse(archive.exists())

    def test_legacy_default_is_preserved_without_declaration(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fallback=root/'post/reports/legacy';self.assertEqual(m.recovery_directory(root,'S03E12',fallback),fallback)

    def test_foreign_and_linked_archives_are_refused(self):
        for kind in ['foreign','linked','episode_link']:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d:
                root=Path(d);(root/'.kwjd').mkdir();cache=root/'volume/cache';cache.mkdir(parents=True);archive=cache.parent/'native25-original-mixes-v1';elsewhere=root/'other';elsewhere.mkdir()
                if kind=='foreign':archive=elsewhere/'native25-original-mixes-v1'
                elif kind=='linked':archive.symlink_to(elsewhere,target_is_directory=True)
                else:archive.mkdir();(archive/'S03E12').symlink_to(elsewhere,target_is_directory=True)
                (root/'.kwjd/storage.json').write_text(json.dumps(dict(schema_version=1,areas=dict(cache=str(cache),audio_recovery=str(archive)))))
                with self.assertRaises(ValueError):m.recovery_directory(root,'S03E12',root/'post/reports')

if __name__ == '__main__':
    unittest.main()
