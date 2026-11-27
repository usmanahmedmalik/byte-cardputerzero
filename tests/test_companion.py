from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageChops, ImageDraw

from byte_app.app import ByteApp
from byte_app.companion import Companion, Pose, draw_creature
from byte_app.core import Repository
from byte_app.platform import LINUX_KEYS
from byte_app.render import Renderer


class CompanionTests(unittest.TestCase):
    def test_grows_sleepy_only_at_home_and_wakes_on_interaction(self):
        creature=Companion(seed=1)
        self.assertEqual(creature.sample(100).state,'idle')
        self.assertEqual(creature.sample(176).state,'tired')
        self.assertEqual(creature.sample(221).state,'asleep')
        creature.interact(222)
        self.assertEqual(creature.sample(222).state,'idle')
        self.assertEqual(creature.sample(500,'focus').state,'focusing')
        self.assertEqual(creature.sample(500,'paused').state,'tired')
        self.assertEqual(creature.sample(500,'complete').state,'celebrating')

    def test_pet_reaction_expires_and_does_not_override_focusing(self):
        creature=Companion(seed=1)
        creature.interact(100,pet=True)
        self.assertEqual(creature.sample(101).state,'happy')
        self.assertEqual(creature.sample(101,'focus').state,'focusing')
        self.assertEqual(creature.sample(104).state,'idle')

    def test_blink_is_brief_and_scheduled_in_real_time(self):
        creature=Companion(seed=2)
        self.assertFalse(creature.sample(100).blink)
        blink=creature.next_blink
        self.assertTrue(creature.sample(blink).blink)
        self.assertFalse(creature.sample(blink+.2).blink)
        self.assertGreater(creature.next_blink,blink+2)

    def test_complete_celebration_hops_then_settles(self):
        creature=Companion(seed=1)
        creature.sample(100,'complete')
        self.assertGreater(creature.sample(100.2,'complete').hop,0)
        self.assertEqual(creature.sample(108,'complete').hop,0)

    def test_full_character_fits_home_and_small_character_fits_timer(self):
        background='#091713'
        for level in (1,3,6):
            for state in ('idle','happy','asleep','focusing','celebrating'):
                for ground,scale,top,bottom in (((160,140),1,5,147),((248,107),.58,27,111),((75,119),.62,27,124)):
                    with self.subTest(level=level,state=state,scale=scale):
                        # Render with a margin to reveal drawing that would otherwise clip.
                        image=Image.new('RGB',(360,210),background)
                        pose=Pose(state=state,hop=8 if state=='celebrating' else 0,squash=.84 if state=='asleep' else 1)
                        draw_creature(ImageDraw.Draw(image),(ground[0]+20,ground[1]+20),scale,pose=pose,level=level)
                        bounds=ImageChops.difference(image,Image.new('RGB',image.size,background)).getbbox()
                        self.assertIsNotNone(bounds)
                        self.assertGreaterEqual(bounds[0],20)
                        self.assertLessEqual(bounds[2],340)
                        self.assertGreaterEqual(bounds[1],top+20)
                        self.assertLessEqual(bounds[3],bottom+20)
                        if scale==1:
                            self.assertGreaterEqual(bounds[3]-bounds[1],90)

    def test_pet_key_keeps_timer_and_xp_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            app=ByteApp(Repository(Path(folder)/'state.json'))
            app.duration=1
            app.start(100)
            app.handle('menu',101)
            app.handle('back',101)
            app.handle(LINUX_KEYS[25],102)
            self.assertEqual(app.companion.sample(102).state,'happy')
            self.assertEqual(app.timer.remaining(102),58)
            self.assertEqual(app.repo.state['xp'],0)
            app.tick(160)
            self.assertEqual(app.repo.state['xp'],10)
            self.assertEqual(len(app.repo.state['history']),1)


if __name__=='__main__': unittest.main()
