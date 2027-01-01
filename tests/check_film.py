import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'plugins/flutter-knowledge/mcp/film.m'
CUT = """import { readFileSync } from 'node:fs';
const { filmPlan } = await import(process.argv[1]);
const { scenes, out } = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(filmPlan(scenes, out)));"""
FRAMEWORKS = ('AppKit', 'AVFoundation', 'CoreImage', 'CoreMedia', 'CoreVideo')
HELPER = r'''
#import <AVFoundation/AVFoundation.h>
#import <AppKit/AppKit.h>

static void paint(CVPixelBufferRef sheet, NSArray *corners) {
  CVPixelBufferLockBaseAddress(sheet, 0);
  uint8_t *all = CVPixelBufferGetBaseAddress(sheet);
  size_t line = CVPixelBufferGetBytesPerRow(sheet), wide = CVPixelBufferGetWidth(sheet), high = CVPixelBufferGetHeight(sheet);
  for (size_t y = 0; y < high; y++)
    for (size_t x = 0; x < wide; x++) {
      NSArray *color = corners[(y >= high / 2) * 2 + (x >= wide / 2)];
      for (int part = 0; part < 3; part++) all[y * line + 4 * x + part] = [color[2 - part] intValue];
      all[y * line + 4 * x + 3] = 255;
    }
  CVPixelBufferUnlockBaseAddress(sheet, 0);
}

static void film(NSDictionary *given) {
  double wide = [given[@"size"][0] doubleValue], high = [given[@"size"][1] doubleValue];
  AVAssetWriter *writer = [AVAssetWriter assetWriterWithURL:[NSURL fileURLWithPath:given[@"file"]] fileType:AVFileTypeMPEG4 error:nil];
  AVAssetWriterInput *input = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo outputSettings:@{AVVideoCodecKey: AVVideoCodecTypeH264, AVVideoWidthKey: @(wide), AVVideoHeightKey: @(high),
    AVVideoColorPropertiesKey: @{AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2, AVVideoTransferFunctionKey: AVVideoTransferFunction_IEC_sRGB, AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2}}];
  if ([given[@"turned"] boolValue]) input.transform = CGAffineTransformMake(0, -1, 1, 0, 0, wide);
  AVAssetWriterInputPixelBufferAdaptor *pixels = [AVAssetWriterInputPixelBufferAdaptor assetWriterInputPixelBufferAdaptorWithAssetWriterInput:input sourcePixelBufferAttributes:@{(id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA), (id)kCVPixelBufferWidthKey: @(wide), (id)kCVPixelBufferHeightKey: @(high)}];
  [writer addInput:input];
  [writer startWriting];
  [writer startSessionAtSourceTime:kCMTimeZero];
  for (NSArray *frame in given[@"frames"]) {
    CVPixelBufferRef sheet = NULL;
    CVPixelBufferPoolCreatePixelBuffer(NULL, pixels.pixelBufferPool, &sheet);
    paint(sheet, frame[1]);
    while (!input.readyForMoreMediaData) usleep(1000);
    [pixels appendPixelBuffer:sheet withPresentationTime:CMTimeMakeWithSeconds([frame[0] doubleValue], 600)];
    CVPixelBufferRelease(sheet);
  }
  [input markAsFinished];
  dispatch_semaphore_t written = dispatch_semaphore_create(0);
  [writer finishWritingWithCompletionHandler:^{ dispatch_semaphore_signal(written); }];
  dispatch_semaphore_wait(written, DISPATCH_TIME_FOREVER);
}

static NSArray *seen(NSDictionary *given) {
  AVAssetImageGenerator *pictures = [AVAssetImageGenerator assetImageGeneratorWithAsset:[AVURLAsset assetWithURL:[NSURL fileURLWithPath:given[@"file"]]]];
  pictures.appliesPreferredTrackTransform = YES;
  pictures.requestedTimeToleranceBefore = pictures.requestedTimeToleranceAfter = kCMTimeZero;
  NSMutableArray *all = [NSMutableArray array];
  NSBitmapImageRep *drawn = nil;
  NSNumber *time = nil;
  for (NSArray *place in given[@"places"]) {
    if (![place[0] isEqual:time]) {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
      CGImageRef image = [pictures copyCGImageAtTime:CMTimeMakeWithSeconds([place[0] doubleValue], 600) actualTime:NULL error:nil];
#pragma clang diagnostic pop
      drawn = [[NSBitmapImageRep alloc] initWithCGImage:image];
      CGImageRelease(image);
      time = place[0];
    }
    NSColor *color = [[drawn colorAtX:[place[1] doubleValue] y:[place[2] doubleValue]] colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    [all addObject:@[@(round(color.redComponent * 255)), @(round(color.greenComponent * 255)), @(round(color.blueComponent * 255))]];
  }
  return all;
}

int main(int count, const char *values[]) {
  @autoreleasepool {
    NSDictionary *given = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(values[1])] options:0 error:nil];
    if (given[@"frames"]) film(given);
    else printf("%s", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:seen(given) options:0 error:nil] encoding:NSUTF8StringEncoding].UTF8String);
  }
}
'''
RED, GREEN, BLUE, GREY, BLACK, GROUND = COLORS = [200, 40, 40], [40, 180, 60], [40, 70, 200], [128, 128, 128], [0, 0, 0], [236, 238, 242]


def run(*command):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=120)
    if done.returncode:
        sys.exit(f"{' '.join(map(str, command))}\n{done.stdout}{done.stderr}")
    return done.stdout


def near(one, other, far=8):
    return all(abs(a - b) <= far for a, b in zip(one, other))


def main():
    if sys.platform != 'darwin':
        sys.exit('The program that cuts a film runs on a Mac with Xcode only.')
    failed = []
    with tempfile.TemporaryDirectory(prefix='film-') as folder:
        folder = Path(folder)
        (folder / 'helper.m').write_text(HELPER)
        frameworks = [part for name in FRAMEWORKS for part in ('-framework', name)]
        for name, source in (('film', SOURCE), ('helper', folder / 'helper.m')):
            run('xcrun', 'clang', '-fobjc-arc', '-O1', '-Wall', '-Werror', '-Wno-implicit-enum-enum-cast', *frameworks, source, '-o', folder / name)

        def helped(**given):
            (folder / 'asked.json').write_text(json.dumps(given))
            return run(folder / 'helper', folder / 'asked.json')

        def raw(name, *frames, size=(400, 800), turned=False):
            corners = [[time, color if isinstance(color[0], list) else [color] * 4] for time, color in frames]
            helped(file=str(folder / name), size=size, turned=turned, frames=corners)
            return str(folder / name)

        def drawn(plan):
            (folder / 'plan.json').write_text(json.dumps(plan))
            run(folder / 'film', folder / 'plan.json')

        def cut(panes, length):
            wide = 20 + sum(pane['frame'][2] + 20 for pane in panes)
            drawn({'ground': '#eceef2', 'line': '#c9ccd4', 'ink': '#1c1d22', 'mark': '#ff2d55', 'rate': 30, 'caption size': 20, 'out': str(folder / 'out.mp4'), 'size': [wide, 900], 'length': length,
                   'captions': [{'place': [20, 850, wide - 40, 40], 'texts': [[0, 'tap Save']]}], 'titles': [], 'panes': [{'radius': 20, 'touches': [], **pane} for pane in panes]})

        def planned(*scenes):
            done = subprocess.run([shutil.which('node'), '--input-type=module', '-e', CUT, (SOURCE.parent / 'film-cut.mjs').as_uri()], input=json.dumps({'scenes': scenes, 'out': str(folder / 'out.mp4')}), capture_output=True, text=True, timeout=60)
            if done.returncode:
                sys.exit(done.stderr)
            plan = json.loads(done.stdout)
            drawn(plan)
            return plan

        def ink(place):
            left, top, wide, high = place
            spots = [[0.5, left + wide * across / 160, top + high * down / 16] for across in range(161) for down in range(1, 16)]
            return any(max(color) < 120 for color in json.loads(helped(file=str(folder / 'out.mp4'), places=spots)))

        colors = raw('colors.mp4', *enumerate([*COLORS, BLACK]))
        as_seen = dict(zip(map(tuple, COLORS), json.loads(helped(file=colors, places=[[at + 0.5, 200, 400] for at in range(len(COLORS))]))))

        def check(what, places, wanted):
            told = json.loads(helped(file=str(folder / 'out.mp4'), places=places))
            wanted = [as_seen.get(tuple(color), color) for color in wanted]
            right = [near(one, other) for one, other in zip(told, wanted)]
            print(f"{'ok  ' if all(right) else 'FAIL'} {what}{'' if all(right) else f': {told} instead of {wanted}'}")
            if not all(right):
                failed.append(what)

        first = raw('first.mp4', (0, RED), (1, GREEN), (1.5, BLACK), (1.56, BLUE), (3, BLACK), (4, GREY))
        second = raw('second.mp4', (0, BLUE), (0.5, RED))
        left, right = {'file': first, 'frame': [20, 20, 400, 800]}, {'file': second, 'frame': [440, 20, 400, 800]}
        middle, beside = (220, 420), (640, 420)
        cut([{**left, 'spans': [[0, 1, 0.5, 0.5], [1, 2, 0.5, 1.4], [2, 3, 1.4, 2.8], [3, 4, 2.8, 3.5], [4, 5, 3.5, 4.2]], 'touches': [[0.4, 0.5, 0.25, 0]]}, {**right, 'spans': [[2, 3, 0, 0.4], [3, 5, 0.4, 0.6]]}], 5)
        check('holds a moment, then plays on', [[0.2, *middle], [0.9, *middle], [1.8, *middle], [2.9, *middle], [4.9, *middle]], [RED, RED, GREEN, BLUE, GREY])
        check('leaves out a picture that was black for an instant', [[2 + number / 30, *middle] for number in range(1, 30, 2)], [GREEN if 1.4 + number / 30 * 1.4 < 1.56 else BLUE for number in range(1, 30, 2)])
        check('keeps what stays black', [[3.8, *middle]], [BLACK])
        check('shows no phone before it was there', [[0.5, *beside], [1.8, *beside], [2.5, *beside], [4.9, *beside]], [GROUND, GROUND, BLUE, RED])
        mark = [0.5, 220, 220]
        check('marks a touch while it lasts', [[0.2, *mark[1:]], [1.1, *mark[1:]]], [RED, RED])
        told, = json.loads(helped(file=str(folder / 'out.mp4'), places=[mark]))
        if near(told, as_seen[tuple(RED)]):
            failed.append('no mark')
            print(f'FAIL shows no mark at a touch: {told}')
        check('rounds the corners of a phone', [[0.5, 22, 22], [0.5, 60, 60]], [GROUND, RED])
        corners = [RED, GREEN, BLUE, GREY]
        lying = raw('lying.mp4', (0, corners), (1, corners), turned=True)
        cut([{'file': lying, 'frame': [20, 20, 800, 400], 'spans': [[0, 2, 0, 1]]}], 2)
        shown = json.loads(helped(file=lying, places=[[0.5, x, y] for x, y in ((100, 100), (700, 100), (100, 300), (700, 300))]))
        check('turns a phone that lies on its side', [[1, 20 + x, 20 + y] for x, y in ((100, 100), (700, 100), (100, 300), (700, 300))], shown)
        if len({tuple(map(round, one)) for one in shown}) < 4:
            failed.append('the four corners are alike')
        spins = raw('spins.mp4', (0, RED), (1, BLACK), *((1 + number / 10, [BLACK, BLACK, BLACK, [30 + number % 2, 30, 30] if number % 7 == 0 else BLACK]) for number in range(1, 20)), (3, GREEN), (4, GREEN))
        cut([{'file': spins, 'frame': [20, 20, 400, 800], 'spans': [[0, 4, 0, 4]]}], 4)
        check('keeps a black screen on which something moves', [[0.5, *middle], [1.2, *middle], [2, *middle], [2.8, *middle], [3.5, *middle]], [RED, BLACK, BLACK, BLACK, GREEN])
        bars = raw('bars.mp4', (0, corners), (1, corners), size=(400, 800))
        cut([{'file': bars, 'crop': [0, 0, 200, 400], 'frame': [20, 20, 400, 800], 'spans': [[0, 2, 0, 1]]}], 2)
        check('leaves out the bars beside a small recording', [[1, 60, 60], [1, 380, 60], [1, 60, 780], [1, 380, 780]], [RED] * 4)

        def scene(*texts, size=(400, 800), file=first, phones=1):
            steps = [{'text': text, 'at': 1500 + 1000 * number, 'touches': [{'at': 1500 + 1000 * number, 'x': 0.5, 'y': 0.25, 'isPull': False}]} for number, text in enumerate(texts)]
            touches = [one for step in steps for one in step['touches']]
            return {'steps': steps, 'over': 1500 + 1000 * len(texts), 'takes': [{'file': file, 'began': 1000, 'shownFrom': 1000, 'size': size, 'touches': touches}] * phones}

        if not shutil.which('node'):
            sys.exit('Node is needed for the plan of a film.')
        plan = planned(scene('tap Save', 'tap Done'))
        left, top, wide, high = plan['panes'][0]['frame']
        start = plan['captions'][0]['texts'][1][0]
        check('shows a plan of the cut', [[0.5, left + wide / 2, top + high * 0.75], [start + 0.2, left + wide / 2, top + high * 0.75], [plan['length'] - 0.5, left + wide / 2, top + high * 0.75]], [RED, GREEN, BLUE])
        for sides, wanted in ((('tap Edit', 'tap Edit'), [False, True, False]), (('tap Edit', 'tap Photo'), [True, False, True])):
            plan = planned(*(scene(text) for text in sides))
            place = plan['captions'][0]['place']
            whole = [plan['panes'][0]['frame'][0], place[1], sum(plan['panes'][-1]['frame'][::2]) - plan['panes'][0]['frame'][0], place[3]]
            told = [ink([whole[0] + whole[2] * (centre - 0.05), whole[1], whole[2] * 0.1, whole[3]]) for centre in (0.25, 0.5, 0.75)]
            print(f"{'ok  ' if told == wanted else 'FAIL'} writes the steps {' and '.join(sides)} where they belong")
            if told != wanted:
                failed.append(f'captions: {told}')
        plan = planned(*[scene('tap Save', size=(800, 400), file=lying, phones=2)] * 2)
        check('draws a film as wide as it gets', [[1, plan['size'][0] - 60, plan['panes'][0]['frame'][1] + 60]], [shown[1]])
        (folder / 'broken.mp4').write_bytes(b'no film')
        (folder / 'plan.json').write_text(json.dumps({**json.loads((folder / 'plan.json').read_text()), 'panes': [{'frame': [20, 20, 400, 800], 'file': str(folder / 'broken.mp4'), 'radius': 20, 'touches': [], 'spans': [[0, 1, 0, 1]]}]}))
        broken = subprocess.run([folder / 'film', folder / 'plan.json'], capture_output=True, text=True, timeout=60)
        if (broken.returncode, broken.stderr) != (1, 'broken.mp4 has no picture in it\n'):
            failed.append('broken')
            print(f'FAIL says what is wrong with a file: {broken}')
    print('All right.' if not failed else f"{len(failed)} failed.")
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
