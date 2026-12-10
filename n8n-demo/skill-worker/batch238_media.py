"""Job-local CPU settings; never edit global VRS configuration."""
import os,sys
from complete_batch238 import context
import media
import core.video_mixer as mixer
mixer.FFMPEG_CPU_THREADS=max(2,min(8,(os.cpu_count() or 8)-2))
media.render(context(sys.argv[1]))
