import math
from pathlib import Path
import random
import tempfile
import time
import unittest
import io
from contextlib import redirect_stderr
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageChops

from byte_app.app import ByteApp, main
from byte_app.companion import Companion, Pose, draw_creature, paint_creature
from byte_app.core import Repository
from byte_app.motion import Accelerometer, MotionFrame, MotionMonitor, MotionTracker, G


class ReaderTests(unittest.TestCase):
    def test_reads_existing_bmi270_with_scale_and_offsets_without_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            other=root/'iio:device0'
            other.mkdir()
            (other/'name').write_text('m5ioe1')
            sensor=root/'iio:device1'
            sensor.mkdir()
            for name,value in {'name':'bmi270','in_accel_scale':'0.002394',
                               'in_accel_x_raw':'10','in_accel_y_raw':'-20','in_accel_z_raw':'4096',
                               'in_accel_x_offset':'-2','in_accel_y_scale':'0.004788'}.items():
                (sensor/name).write_text(value)
            before={p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in sensor.iterdir()}
            reader=Accelerometer(root)
            self.assertTrue(reader.discover())
            actual=reader.read()
            self.assertAlmostEqual(actual[0],8*.002394)
            self.assertAlmostEqual(actual[1],-20*.004788)
            self.assertAlmostEqual(actual[2],4096*.002394)
            self.assertEqual(before,{p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in sensor.iterdir()})
            (sensor/'in_accel_z_raw').write_text('nan')
            with self.assertRaises(ValueError): reader.read()
            (sensor/'in_accel_scale').write_text('-1')
            self.assertFalse(reader.discover())

    def test_missing_sensor_exits_monitor_promptly_and_returns_no_motion(self):
        with tempfile.TemporaryDirectory() as folder:
            started=time.monotonic()
            with MotionMonitor(folder) as monitor:
                self.assertFalse(monitor.poll(time.monotonic()).available)
            self.assertFalse(monitor.worker.is_alive())
            self.assertLess(time.monotonic()-started,.5)

    def test_snapshot_delivers_events_once_and_discards_stale_readings(self):
        monitor=MotionMonitor('/missing')
        frame=MotionFrame(10,True,.3,True,'pickup')
        monitor.latest=frame
        monitor.pending=[frame]
        self.assertEqual(monitor.poll(10.1).event,'pickup')
        self.assertEqual(monitor.poll(10.2).event,'')
        self.assertFalse(monitor.poll(11).available)


class DetectionTests(unittest.TestCase):
    def test_all_four_tilt_directions_are_detected_before_pickup_classification(self):
        for axis,direction in ((0,-1),(0,1),(1,-1),(1,1)):
            with self.subTest(axis=axis,direction=direction):
                tracker=self.calibrated()
                vector=[0.,0.,G*math.cos(math.radians(15))]
                vector[axis]=G*math.sin(math.radians(15))*direction
                for i in range(10):frame=tracker.update(1.1+i*.1,tuple(vector))
                value=frame.tilt if axis==0 else frame.tilt_y
                self.assertGreater(value*direction,.5)

    def test_forward_backward_tilt_works_with_an_upright_resting_pose(self):
        for direction in (-1,1):
            tracker=MotionTracker()
            for i in range(11):tracker.update(i*.1,(0,G,0))
            for i in range(10):
                frame=tracker.update(1.1+i*.1,(0,G*math.cos(math.radians(20)),-direction*G*math.sin(math.radians(20))))
            self.assertGreater(frame.tilt_y*direction,.7)

    def calibrated(self, **kwargs):
        tracker=MotionTracker(**kwargs)
        for i in range(11): tracker.update(i*.1,(0,0,G))
        self.assertIsNotNone(tracker.rest)
        return tracker

    def test_resting_sensor_noise_does_not_wake_or_shift_creature(self):
        tracker=self.calibrated()
        rng=random.Random(4)
        for i in range(200):
            frame=tracker.update(1.1+i*.1,tuple(v+rng.uniform(-.02,.02) for v in (0,0,G)))
            self.assertTrue(frame.available)
            self.assertFalse(frame.lifted)
            self.assertEqual(frame.event,'')
            self.assertEqual(frame.tilt,0)

    def test_slow_startup_rotation_waits_for_a_stable_calibration(self):
        tracker=MotionTracker()
        for i in range(40):
            angle=i*.025
            frame=tracker.update(i*.1,(G*math.sin(angle),0,G*math.cos(angle)))
            self.assertFalse(frame.available)
        self.assertIsNone(tracker.rest)
        for i in range(12): tracker.update(4+i*.1,(0,0,G))
        self.assertIsNotNone(tracker.rest)

    def test_one_short_bump_is_not_a_pickup(self):
        tracker=self.calibrated()
        frame=tracker.update(1.1,(0,0,G*1.3))
        self.assertFalse(frame.lifted)
        for i in range(20):
            frame=tracker.update(1.2+i*.1,(0,0,G))
            self.assertEqual(frame.event,'')
            self.assertFalse(frame.lifted)

    def test_pickup_tilt_and_return_to_rest_produce_one_event_each(self):
        tracker=self.calibrated()
        events=[]
        for i in range(20):
            frame=tracker.update(1.1+i*.1,(G*.5,0,G*.866))
            if frame.event: events.append(frame.event)
        self.assertTrue(frame.lifted)
        self.assertGreater(frame.tilt,.5)
        self.assertLessEqual(frame.tilt,1)
        for i in range(40):
            frame=tracker.update(3.1+i*.1,(0,0,G))
            if frame.event: events.append(frame.event)
        self.assertEqual(events,['pickup','setdown'])
        self.assertFalse(frame.lifted)

    def test_axis_choice_inversion_and_stale_gap_recalibrate(self):
        tracker=self.calibrated(axis=1,inverted=True)
        for i in range(12): frame=tracker.update(1.1+i*.1,(0,G*.5,G*.866))
        self.assertLess(frame.tilt,-.5)
        self.assertFalse(tracker.update(10,(0,0,G)).available)
        self.assertFalse(tracker.lifted)
        with self.assertRaises(ValueError): tracker.update(11,(float('nan'),0,G))


class ReactionTests(unittest.TestCase):
    def test_visible_travel_follows_both_axes_and_eases_back_to_centre(self):
        creature=Companion(seed=1)
        for i in range(12):
            now=100+i*.1
            creature.motion(now,MotionFrame(now,True,.8,True,tilt_y=-.8))
            pose=creature.sample(now)
        self.assertGreater(pose.move_x,.7)
        self.assertLess(pose.move_y,-.7)
        self.assertGreater(abs(pose.kick),0)
        same=creature.sample(now)
        self.assertEqual((pose.move_x,pose.move_y),(same.move_x,same.move_y))
        creature.motion(102,MotionFrame(102))
        for i in range(20):pose=creature.sample(102+i*.1)
        self.assertLess(abs(pose.move_x),.01)
        self.assertLess(abs(pose.move_y),.01)

    def test_full_sprite_travel_is_obvious_and_stays_inside_the_screen(self):
        bg='#091713'
        centres={}
        for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):
            image=Image.new('RGB',(320,170),bg)
            paint_creature(image,(160,140),pose=Pose(state='balancing',lean=dx,move_x=dx,move_y=dy,kick=.8))
            box=ImageChops.difference(image,Image.new('RGB',image.size,bg)).getbbox()
            centres[dx,dy]=((box[0]+box[2])/2,(box[1]+box[3])/2)
            self.assertGreaterEqual(box[0],8)
            self.assertGreaterEqual(box[1],24)
            self.assertLessEqual(box[2],312)
            self.assertLessEqual(box[3],146)
        self.assertGreater(centres[1,0][0]-centres[-1,0][0],100)
        self.assertGreater(centres[0,1][1]-centres[0,-1][1],20)

    def test_large_growth_and_diagonal_movement_cannot_cover_focus_controls(self):
        bg='#091713'
        for dx,dy in ((-1,-1),(-1,1),(1,-1),(1,1)):
            for ground,scale,arena,amount in (((160,140),1,(8,24,312,146),1),((248,107),.58,(188,28,310,110),.25)):
                image=Image.new('RGB',(320,170),bg)
                pose=Pose(state='surprised',lean=dx*amount,move_x=dx*amount,move_y=dy*amount,dangle=amount,hop=3*amount,kick=amount)
                paint_creature(image,ground,scale,pose=pose,level=6,arena=arena)
                box=ImageChops.difference(image,Image.new('RGB',image.size,bg)).getbbox()
                self.assertGreaterEqual(box[0],arena[0])
                self.assertGreaterEqual(box[1],arena[1])
                self.assertLessEqual(box[2],arena[2])
                self.assertLessEqual(box[3],arena[3])

    def test_foreground_lifecycle_closes_motion_when_render_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch('byte_app.platform.FramebufferDisplay') as display, patch('byte_app.platform.EvdevKeyboard') as keyboard, patch('byte_app.motion.MotionMonitor') as motion, redirect_stderr(io.StringIO()):
                keyboard.return_value.__enter__.return_value.poll.return_value=[]
                motion.return_value.__enter__.return_value.poll.return_value=MotionFrame(0)
                display.return_value.__enter__.return_value.present.side_effect=RuntimeError('test display failure')
                self.assertEqual(main(['--backend','framebuffer','--state-file',str(Path(folder)/'state.json')]),1)
                motion.return_value.__exit__.assert_called_once()
                keyboard.return_value.__exit__.assert_called_once()
                display.return_value.__exit__.assert_called_once()

    def test_no_motion_flag_does_not_start_sensor_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch('byte_app.platform.FramebufferDisplay'),patch('byte_app.platform.EvdevKeyboard') as keyboard,patch('byte_app.motion.MotionMonitor') as motion:
                keyboard.return_value.__enter__.return_value.poll.return_value=['quit']
                self.assertEqual(main(['--backend','framebuffer','--no-motion','--state-file',str(Path(folder)/'state.json')]),0)
                motion.assert_not_called()

    def test_pickup_wakes_sleeping_character_then_setdown_settles(self):
        creature=Companion(seed=1)
        creature.sample(0)
        self.assertEqual(creature.sample(130).state,'asleep')
        creature.motion(131,MotionFrame(131,True,.6,True,'pickup'))
        pose=creature.sample(131)
        self.assertEqual(pose.state,'surprised')
        self.assertGreater(pose.dangle,0)
        self.assertGreater(pose.lean,0)
        self.assertEqual(creature.sample(133).state,'balancing')
        creature.motion(134,MotionFrame(134,True,0,False,'setdown'))
        self.assertEqual(creature.sample(134).state,'settling')
        self.assertEqual(creature.sample(136).state,'idle')
        creature.motion(137,MotionFrame(137))
        self.assertFalse(creature.lifted)
        self.assertEqual(creature.tilt,0)

    def test_motion_during_focus_stays_subtle_and_cannot_change_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            app=ByteApp(Repository(Path(folder)/'state.json'))
            app.duration=1
            app.start(100)
            app.companion.motion(110,MotionFrame(110,True,1,True,'pickup'))
            pose=app.companion.sample(110,'focus')
            self.assertEqual(pose.state,'focusing')
            self.assertLessEqual(abs(pose.lean),.25)
            self.assertEqual(app.screen,'focus')
            self.assertEqual(app.timer.remaining(110),50)
            home_pose=app.companion.sample(110,'home',calm=True)
            self.assertNotEqual(home_pose.state,'surprised')
            self.assertLessEqual(abs(home_pose.lean),.25)
            self.assertEqual(app.repo.state['xp'],0)
            app.companion.motion(120,MotionFrame(120,True,0,False,'setdown'))
            self.assertLess(abs(app.companion.sample(120,'focus').squash-1),.02)
            app.tick(160)
            self.assertEqual(app.repo.state['xp'],10)
            self.assertEqual(len(app.repo.state['history']),1)

    def test_tilt_and_dangling_feet_remain_inside_home_and_focus_layouts(self):
        bg='#091713'
        for ground,scale,top,bottom,quiet in (((160,140),1,5,147,1),((248,107),.58,27,111,.25)):
            for lean in (-quiet,quiet):
                for level in (1,6):
                    with self.subTest(scale=scale,lean=lean,level=level):
                        image=Image.new('RGB',(360,210),bg)
                        pose=Pose(state='surprised',lean=lean,dangle=quiet,hop=3*quiet)
                        draw_creature(ImageDraw.Draw(image),(ground[0]+20,ground[1]+20),scale,pose=pose,level=level)
                        box=ImageChops.difference(image,Image.new('RGB',image.size,bg)).getbbox()
                        self.assertGreaterEqual(box[0],20)
                        self.assertLessEqual(box[2],340)
                        self.assertGreaterEqual(box[1],top+20)
                        self.assertLessEqual(box[3],bottom+20)


if __name__=='__main__': unittest.main()
