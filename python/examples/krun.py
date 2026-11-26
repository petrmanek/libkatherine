#!/usr/bin/env python3
# Example: configure and perform data-driven acquisition.
#
# Copyright (c) 2018 Petr Mánek.
# This software is distributed under the terms of the MIT License, copied verbatim in the file "LICENSE".
#
# SPDX-License-Identifier: MIT

from timeit import default_timer as timer
import sys

from kargs import wants_help
import katherine as k

# Set the following flag to inject test pulses into a small subset of
# pixels during the acquisition.
TEST_PULSE = False


def paint_test_pixels(px_config):
    # Enable test pulses for pixels forming the letter 'P' (chosen because
    # it is asymmetric in both axes, making image orientation verifiable).
    shape = ['XXX.',
             'X..X',
             'XXX.',
             'X...',
             'X...']
    scale = 5          # each shape cell becomes a scale x scale block of pixels
    x0, y0 = 120, 120  # bottom-left corner of the shape
    n_rows = len(shape)
    n_painted = 0

    for row, line in enumerate(shape):
        for col, px in enumerate(line):
            if px != 'X':
                continue
            for dy in range(scale):
                for dx in range(scale):
                    # Rows of the shape are listed top-down while the Y axis
                    # grows upwards, hence the flipped row index.
                    x = x0 + scale * col + dx
                    y = y0 + scale * (n_rows - 1 - row) + dy

                    if not (0 <= x <= 255 and 0 <= y <= 255):
                        print('Test pulse pixel at X = %d,\t Y = %d is out of bounds, skipping.' % (x, y))
                        continue

                    px_config.set_test_bit(x, y, True)
                    n_painted += 1

    print('Test pulses enabled for %d pixels.' % n_painted)


def configure():
    # For now, these constants are hard-coded.
    # This configuration will produce meaningful results only for: I8-W0036

    # We will configure settings from the most general to the most specific.
    # First we start with settings common to all chips.
    c = k.Tpx3Config(1)

    c.frame_duration_seconds = 10.0
    c.frame_count       = 1
    c.bias              = [150]  # V

    # The trigger objects can be used to delay the beginning or the end of an
    # acquisition based on external signals, connected to GPIO ports. Here we
    # just disable all, so that data collection starts immediately and stops
    # after a set time elapses.
    c.start_trigger     = k.Trigger(use_trigger=False)
    c.stop_trigger      = k.Trigger(use_trigger=False)

    # Next we proceed to settings that only apply to Timepix3 chips.
    c.readout_mode      = k.Tpx3ReadoutMode.DATA_DRIVEN
    c.px_mode           = k.Tpx3PxMode.TOA_TOT
    c.fast_vco_enable   = True

    c.clock_frequency   = k.Tpx3Freq.FREQ_40
    c.clock_phase       = k.Tpx3Phase.PHASE_1

    # The DAC setpoints determine how signals are digitized in all pixels.
    # For instance, Vthreshold_coarse and _fine sets the threshold voltage.
    dacs = k.Tpx3Dacs()
    dacs.Ibias_Preamp_ON       = 128
    dacs.Ibias_Preamp_OFF      = 8
    dacs.Vpreamp_NCAS          = 128
    dacs.Ibias_Ikrum           = 15
    dacs.Vfbk                  = 164
    dacs.Vthreshold_fine       = 367
    dacs.Vthreshold_coarse     = 7
    dacs.Ibias_DiscS1_ON       = 100
    dacs.Ibias_DiscS1_OFF      = 8
    dacs.Ibias_DiscS2_ON       = 128
    dacs.Ibias_DiscS2_OFF      = 8
    dacs.Ibias_PixelDAC        = 128
    dacs.Ibias_TPbufferIn      = 128
    dacs.Ibias_TPbufferOut     = 128
    dacs.VTP_coarse            = 128
    dacs.VTP_fine              = 256
    dacs.Ibias_CP_PLL          = 128
    dacs.PLL_Vcntrl            = 128

    # Now we load values that will be set into registers of individual pixels.
    # These are typically kept in a binary file, which needs to be supplied
    # for each chip individually after chips are equalized. Alternatively,
    # libkatherine also provides a number of functions to create these values
    # from scratch in memory, or manipulate individual pixels (e.g. for tests).
    #
    # Reported here rather than as a traceback, as krun.c reports it inline:
    # a missing calibration file is not a readout that would not answer.
    try:
        px_config = k.Tpx3PxConfig.from_bmc('chipconfig.bmc')
    except (k.Error, OSError) as e:
        print('Cannot load pixel configuration. Does the file exist?')
        print('Reason: %s' % e)
        sys.exit(1)

    # Test pulses are disabled unless requested above. Even though a new
    # Tpx3Config keeps them off, it is a good practice not to rely on that.
    c.test_pulses = k.Tpx3TestPulseConfig()

    if TEST_PULSE:
        # If enabled, they are generated in a common way for all chips. Below
        # we will see, however, that each chip can define its own test-pulse
        # voltage using the "VTP" DAC setting.
        c.test_pulses = k.Tpx3TestPulseConfig(
            enabled=True,
            count=100,
            period=6401)  # clock cycles, ~160 us @ 40 MHz

        # Pulse the analog front-end with amplitude given by the difference
        # of the two DACs: |128 * 5 mV - 352 * 2.5 mV| = 240 mV.
        dacs.VTP_coarse = 128
        dacs.VTP_fine   = 352

        # And of course, each pixel in the chip gets a "test" bit which determines
        # whether test pulses are injected into it or not. We can demonstrate this
        # by flipping this bit in a specific subset of pixels to paint a recognizable
        # picture.
        paint_test_pixels(px_config)

    # And now we configure the first Timepix3 chip specifically. If the readout
    # carries more chips than one, the following block has to be repeated for
    # each chip.
    c.set_gray_disable(0, False)
    c.set_polarity(0, k.Polarity.HOLES)
    c.set_dacs(0, dacs)
    c.set_pixels(0, px_config)

    return c


class MyObserver(k.AcquisitionObserver):
    def __init__(self):
        self.n_hits = 0

    def frame_started(self, frame_idx):
        self.n_hits = 0
        
        print('Started frame %d.' % frame_idx)
        # The labels have to name what is actually printed below; these said
        # ToA and fToA while four columns of timestamp and ToT went out.
        print('Chip\tX\tY\tTimestamp\tToT')

    def frame_ended(self, frame_idx, completed, info):
        print('')
        print('Ended frame %d.' % frame_idx)
        print(' - tpx3->katherine lost %d pixels' % info.lost_pixels)
        print(' - katherine->pc sent %d pixels' % info.sent_pixels)
        print(' - katherine->pc received %d pixels' % info.received_pixels)
        print(' - state: %s' % ('completed' if completed else 'not completed'))
        print(' - start time: %d' % info.start_time)
        print(' - end time: %d' % info.end_time)

        # One tail per chip on a second-generation readout, and the chips'
        # timers need not agree. Only the first is shown here; a multi-chip
        # program walks info.reporting_chips, as the C and C++ examples say.
        if info.reporting_chips > 1:
            print(' - note: %d chips reported, only the first is shown'
                  % info.reporting_chips)

    def pixels_received(self, pixels):
        self.n_hits += len(pixels)

        for px in pixels:
            print('%d\t%d\t%d\t%d\t%d' % (px.chip, px.x, px.y, px.timestamp, px.tot))


def print_chip_id(device):
    chip_id = device.get_chip_id(0)
    print('Chip ID: %s' % chip_id)


def run_acquisition(dev, c):
    acq = k.Acquisition(dev, k.TPX3_MD_SIZE() * 34952533, k.Tpx3PxFastToaTot.RAW_SIZE() * 4096, 500, 10000)
    acq.observer = MyObserver()

    print('Acquisition started')
    acq.begin(c)

    tic = timer()
    acq.read()
    toc = timer()

    duration = toc - tic

    print('Acquisition completed:')
    print(' - state: %s' % acq.state)
    print(' - received %d complete frames' % acq.completed_frames)
    print(' - dropped %d measurement data' % acq.dropped_measurement_data)
    print(' - total hits: %d' % acq.observer.n_hits)
    print(' - total duration: %f s' % duration)
    print(' - throughput: %f hits/s' % (acq.observer.n_hits / duration))


def usage(out, argv0):
    """To stdout for --help; this example has no usage error to report,
    every argument being an address."""
    print('Usage: %s [<address>]' % argv0, file=out)
    print('  e.g. %s udp://192.168.1.42' % argv0, file=out)
    print('  Runs one acquisition against the readout and reports its throughput.', file=out)
    print('  Needs chipconfig.bmc in the working directory.', file=out)
    print('  With no argument, uses udp://192.168.1.145.', file=out)


if __name__ == '__main__':
    if wants_help(sys.argv):
        usage(sys.stdout, sys.argv[0])
        sys.exit(0)

    # As krun.c and krunxx.cpp: the first argument names the readout, and
    # the default is what the example ships with.
    remote_address = sys.argv[1] if len(sys.argv) > 1 else 'udp://192.168.1.145'
    print('Using remote address: %s' % remote_address)

    try:
        device = k.Device(remote_address)
    except k.Error as e:
        print('Cannot initialize device. Is the address correct?')
        print('Reason: %s' % e)
        sys.exit(6)

    # The configuration holds per-chip settings, and must correspond in size to
    # the number of detected chips. Here we assume exactly 1 chip for the sake
    # of simplicity, however in other applications users may wish to retrieve
    # the number of detected chips at runtime (see device.info.chip_count) or
    # use an adequate upper bound.
    expected_chip_count = 1
    if device.info.chip_count != expected_chip_count:
        print('Refusing to proceed due to chip count mismatch: expected %d, but got %d instead.'
              % (expected_chip_count, device.info.chip_count))
        sys.exit(6)

    config = configure()

    print_chip_id(device)
    run_acquisition(device, config)
