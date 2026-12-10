import unittest
from types import SimpleNamespace
from source_captions import caption_words, anchor_deltas


class SourceCaptionTests(unittest.TestCase):
    def test_words_preserve_timing_and_cover_source(self):
        document = {'events': [{'tStartMs': i * 1000, 'segs': [{'utf8': ' word'}]} for i in range(120)]}
        words = caption_words(document, 120)
        self.assertEqual(len(words), 120)
        self.assertEqual(words[30]['start_ms'], 30000)
        self.assertLessEqual(words[-1]['end_ms'], 120000)
        self.assertEqual(''.join(w['word'] for w in words[:2]).strip(), 'word word')

    def test_incomplete_caption_track_is_rejected(self):
        document = {'events': [{'tStartMs': i * 1000, 'segs': [{'utf8': ' word'}]} for i in range(120)]}
        with self.assertRaisesRegex(ValueError, 'complete audio'):
            caption_words(document, 3600)

    def test_audio_anchor_matches_content_and_measures_offset(self):
        text = 'một hai ba bốn năm sáu bảy tám chín mười'.split()
        captions = [{'word': w, 'start_ms': 10000 + i * 500 + 100} for i, w in enumerate(text)]
        recognized = [SimpleNamespace(words=[SimpleNamespace(word=w, start=i * .5) for i, w in enumerate(text)])]
        self.assertEqual(anchor_deltas(captions, recognized, 10), [100] * 6)
        with self.assertRaisesRegex(ValueError, 'not confirmed'):
            anchor_deltas(captions, [SimpleNamespace(words=[])], 10)


if __name__ == '__main__':
    unittest.main()
