import tempfile,unittest
from pathlib import Path
from complete_batch238 import install_verified_repair
from server import digest
from media import write

class CorrectiveDeliveryTests(unittest.TestCase):
    def test_verified_repair_preserves_old_delivery_and_rejects_unexpected_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);work=root/'working';work.mkdir();(work/'orientation_repair').mkdir()
            dest=root/'Kenh2_Video07.mp4';candidate=work/'final_candidate.mp4'
            dest.write_bytes(b'previous reviewed video');candidate.write_bytes(b'repaired video')
            write(work/'content_plan.json',{'output_basename':'Kenh2_Video07'})
            proof={'status':'verified','old_candidate_sha256':digest(dest),'new_candidate_sha256':digest(candidate)}
            write(work/'orientation_repair/manifest.json',proof)
            c={'work':str(work),'project':str(root)}
            dest.write_bytes(b'other unexpected final')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):install_verified_repair(c)
            self.assertEqual(dest.read_bytes(),b'other unexpected final')
            self.assertFalse((work/'delivered_before_orientation_repair.mp4').exists())
            dest.write_bytes(b'previous reviewed video');install_verified_repair(c)
            self.assertEqual(dest.read_bytes(),b'repaired video')
            self.assertEqual((work/'delivered_before_orientation_repair.mp4').read_bytes(),b'previous reviewed video')

if __name__=='__main__':unittest.main()
