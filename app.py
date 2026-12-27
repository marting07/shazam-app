"""
app.py
======

Graphical desktop application for recognising music using
fingerprinting.  The application is built with PyQt6 and uses the
``sounddevice`` library to capture audio from the microphone.  It
invokes the fingerprinting system defined in ``fingerprint.py`` to
identify the captured snippet against a pre‑built database.

Note
----
This application requires PyQt6 and sounddevice to be installed.  If
they are not already available on your system, you can install them
with:

    pip install PyQt6 sounddevice

Because audio capture and GUI operations cannot be easily
demonstrated in this environment, the application code is provided as
a reference implementation for you to run locally.
"""

import os
import argparse
import threading
from io import BytesIO

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QPushButton, QLabel, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSignal

import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write as wavwrite

from fingerprint import FINGERPRINT_SAMPLE_RATE, FingerprintDB


def capture_and_recognise(db: FingerprintDB) -> tuple[int | None, int]:
    """Preserve the PCM16 query format without persisting microphone audio."""
    recording = sd.rec(5 * FINGERPRINT_SAMPLE_RATE, samplerate=FINGERPRINT_SAMPLE_RATE,
                       channels=1, dtype="float32")
    sd.wait()
    pcm = np.int16(np.clip(recording[:, 0], -1.0, 1.0) * 32767)
    with BytesIO() as wav:
        wavwrite(wav, FINGERPRINT_SAMPLE_RATE, pcm)
        wav.seek(0)
        return db.recognise(wav)


class MainWindow(QWidget):
    """
    Main window of the MiniShazam application.

    Two Qt signals are defined to safely communicate results from the
    background recording thread back to the GUI thread:

    * ``finished`` – emitted with ``(track_id, score)`` when the
      recognition completes.
    * ``error_signal`` – emitted with a string message if an error
      occurs during recording or recognition.
    """
    # signal emitted when a recording has been processed; track_id may be None
    finished = pyqtSignal(object, int)
    # signal emitted when an exception occurs
    error_signal = pyqtSignal(str)
    def __init__(self, db_path: str):
        super().__init__()
        self.setWindowTitle("MiniShazam")
        self.db = FingerprintDB.load(db_path)

        layout = QVBoxLayout()
        self.label = QLabel("Press 'Start Recording' to identify a song")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        # Use AlignmentFlag in PyQt6
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)

        self.button = QPushButton("Start Recording")
        self.button.clicked.connect(self.handle_record)
        layout.addWidget(self.button)

        self.setLayout(layout)

        # Connect signals to handlers
        self.finished.connect(self.on_recognition_finished)
        self.error_signal.connect(self.on_error)

    def handle_record(self):
        # Disable button to prevent re‑entrancy
        self.button.setEnabled(False)
        self.label.setText("Recording... please make some noise!")

        def record_and_identify():
            try:
                track_id, score = capture_and_recognise(self.db)
                # Emit result via signal.  Use emit() to notify the GUI thread.
                self.finished.emit(track_id, score)
            except Exception as e:
                # Emit error via signal
                self.error_signal.emit(str(e))

        # Start background thread
        threading.Thread(target=record_and_identify, daemon=True).start()

    def on_recognition_finished(self, track_id: object, score: int) -> None:
        """
        Slot called in the GUI thread when a recording has been
        processed.  Updates the label with the result and re‑enables
        the record button.
        """
        # Score threshold: require at least 5 matching hash tokens
        if track_id is None or score < 5:
            self.label.setText("No match found")
        else:
            meta = self.db.metadata.get(track_id, {})
            title = meta.get("title", "Unknown title")
            artist = meta.get("artist", "Unknown artist")
            self.label.setText(f"Matched: {title} by {artist}\nScore: {score}")
        self.button.setEnabled(True)

    def on_error(self, message: str) -> None:
        """
        Slot called in the GUI thread when an exception occurs.  Displays
        an error message box and resets the UI state.
        """
        QMessageBox.critical(self, "Error", message)
        self.button.setEnabled(True)
        self.label.setText("Press 'Start Recording' to identify a song")


def main():
    parser = argparse.ArgumentParser(description="MiniShazam desktop app")
    parser.add_argument(
        "--db-path",
        default=os.path.join(os.getcwd(), "music_db", "fingerprints.pkl"),
        help="Path to fingerprint database (.pkl).",
    )
    args = parser.parse_args()

    db_path = os.path.abspath(args.db_path)
    if not os.path.isfile(db_path):
        raise FileNotFoundError(
            f"Fingerprint database not found at {db_path}. Please run build_db.py first."
        )
    app = QApplication([])
    window = MainWindow(db_path)
    window.resize(400, 200)
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
