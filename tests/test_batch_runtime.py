import gc
import contextlib
import io
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest.mock import patch

import build_db
import evaluate_dataset
from batch_runtime import suspended_cyclic_gc


class BatchRuntimeTests(unittest.TestCase):
    def setUp(self):
        original = gc.isenabled()
        self.addCleanup(gc.enable if original else gc.disable)
        gc.enable()

    def test_auto_gc_is_disabled_only_inside_context(self):
        with suspended_cyclic_gc():
            self.assertFalse(gc.isenabled())
        self.assertTrue(gc.isenabled())

    def test_previously_disabled_state_is_preserved(self):
        gc.disable()
        with suspended_cyclic_gc():
            self.assertFalse(gc.isenabled())
        self.assertFalse(gc.isenabled())

    def test_exception_restores_previous_state(self):
        with self.assertRaisesRegex(RuntimeError, "test failure"):
            with suspended_cyclic_gc():
                raise RuntimeError("test failure")
        self.assertTrue(gc.isenabled())

    def test_nested_contexts_restore_outer_state(self):
        with suspended_cyclic_gc():
            with suspended_cyclic_gc():
                self.assertFalse(gc.isenabled())
            self.assertFalse(gc.isenabled())
        self.assertTrue(gc.isenabled())

    def test_reference_count_cleanup_still_occurs(self):
        class Resource:
            pass

        with suspended_cyclic_gc():
            resource = Resource()
            reference = weakref.ref(resource)
            del resource
            self.assertIsNone(reference())

    def test_batch_entrypoints_use_context_and_restore_state(self):
        for module in (build_db, evaluate_dataset):
            with self.subTest(module=module.__name__):
                def run():
                    self.assertFalse(gc.isenabled())

                with patch.object(module, "_run", side_effect=run) as wrapped:
                    module.main()
                    wrapped.assert_called_once_with()
                self.assertTrue(gc.isenabled())

    def test_batch_entrypoint_failure_restores_state(self):
        for module in (build_db, evaluate_dataset):
            with self.subTest(module=module.__name__):
                with patch.object(module, "_run", side_effect=RuntimeError("test failure")):
                    with self.assertRaisesRegex(RuntimeError, "test failure"):
                        module.main()
                self.assertTrue(gc.isenabled())

    def test_builder_reports_completed_tracks_and_successful_save(self):
        with tempfile.TemporaryDirectory() as directory:
            for filename in ("first.wav", "second.wav"):
                (Path(directory) / filename).touch()
            output = io.StringIO()
            with patch("sys.argv", ["build_db.py", "--music-dir", directory]):
                with patch("build_db.FingerprintDB") as database:
                    with contextlib.redirect_stdout(output):
                        build_db.main()
                    self.assertEqual(database.return_value.add_track.call_count, 2)
                    database.return_value.save.assert_called_once()
            self.assertIn("Tracks completed: 1/2", output.getvalue())
            self.assertIn("Tracks completed: 2/2", output.getvalue())
            self.assertIn("Database saved:", output.getvalue())


if __name__ == "__main__":
    unittest.main()
