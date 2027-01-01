#import <AVFoundation/AVFoundation.h>
#import <AppKit/AppKit.h>
#import <CoreImage/CoreImage.h>

static const double Pulse = 0.55, Trail = 0.35, Longest = 1.0, Flash = 0.2, Bits = 2;
static const int32_t Clock = 600;

static CIContext *painter;
static CGColorSpaceRef colors;

static NSColor *colorOf(NSString *hex) {
  unsigned value = 0;
  [[NSScanner scannerWithString:[hex stringByReplacingOccurrencesOfString:@"#" withString:@""]] scanHexInt:&value];
  return [NSColor colorWithSRGBRed:((value >> 16) & 255) / 255.0 green:((value >> 8) & 255) / 255.0 blue:(value & 255) / 255.0 alpha:1];
}

static CGRect rectOf(NSArray *numbers) {
  return CGRectMake([numbers[0] doubleValue], [numbers[1] doubleValue], [numbers[2] doubleValue], [numbers[3] doubleValue]);
}

static CIImage *drawn(CGSize size, void (^draw)(CGContextRef context)) {
  CGContextRef context = CGBitmapContextCreate(NULL, size.width, size.height, 8, 0, colors, kCGImageAlphaPremultipliedLast);
  CGContextTranslateCTM(context, 0, size.height);
  CGContextScaleCTM(context, 1, -1);
  [NSGraphicsContext saveGraphicsState];
  NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithCGContext:context flipped:YES];
  draw(context);
  [NSGraphicsContext restoreGraphicsState];
  CGImageRef made = CGBitmapContextCreateImage(context);
  CIImage *image = [CIImage imageWithCGImage:made];
  CGImageRelease(made);
  CGContextRelease(context);
  return image;
}

static void say(NSString *text, CGRect place, double size, NSString *color, BOOL isBold) {
  NSMutableParagraphStyle *style = [NSMutableParagraphStyle new];
  style.alignment = NSTextAlignmentCenter;
  style.lineBreakMode = NSLineBreakByTruncatingTail;
  NSDictionary *look = @{
    NSFontAttributeName: [NSFont systemFontOfSize:size weight:isBold ? NSFontWeightSemibold : NSFontWeightRegular],
    NSForegroundColorAttributeName: colorOf(color),
    NSParagraphStyleAttributeName: style,
  };
  double high = [text sizeWithAttributes:look].height;
  [text drawInRect:CGRectMake(place.origin.x, place.origin.y + (place.size.height - high) / 2, place.size.width, high) withAttributes:look];
}

static BOOL isBlack(CVPixelBufferRef pixels) {
  CVPixelBufferLockBaseAddress(pixels, kCVPixelBufferLock_ReadOnly);
  const uint8_t *all = CVPixelBufferGetBaseAddress(pixels);
  size_t line = CVPixelBufferGetBytesPerRow(pixels), wide = CVPixelBufferGetWidth(pixels), high = CVPixelBufferGetHeight(pixels);
  BOOL isDark = YES;
  for (int spot = 0; spot < 400 && isDark; spot++) {
    const uint8_t *pixel = all + line * (high * (spot / 20 * 2 + 1) / 40) + 4 * (wide * (spot % 20 * 2 + 1) / 40);
    isDark = pixel[0] < 8 && pixel[1] < 8 && pixel[2] < 8;
  }
  CVPixelBufferUnlockBaseAddress(pixels, kCVPixelBufferLock_ReadOnly);
  return isDark;
}

@interface Frame : NSObject
@property(strong) CIImage *image;
@property double at;
@property BOOL isBlack;
@end

@implementation Frame
@end

@interface Pane : NSObject
@property CGRect frame;
@property(strong) NSArray *spans, *touches, *crop;
@property(strong) AVAssetReader *reader;
@property(strong) AVAssetReaderTrackOutput *frames;
@property(strong) NSMutableArray<Frame *> *later;
@property(strong) CIImage *shown;
@property(strong) Frame *next;
@property CGAffineTransform turn;
@property BOOL isOn;
@end

@implementation Pane
+ (instancetype)of:(NSDictionary *)given {
  Pane *pane = [Pane new];
  pane.frame = rectOf(given[@"frame"]);
  pane.spans = given[@"spans"];
  pane.touches = given[@"touches"];
  pane.crop = given[@"crop"];
  pane.later = [NSMutableArray array];
  AVURLAsset *film = [AVURLAsset assetWithURL:[NSURL fileURLWithPath:given[@"file"]]];
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
  AVAssetTrack *track = [film tracksWithMediaType:AVMediaTypeVideo].firstObject;
#pragma clang diagnostic pop
  if (!track) return nil;
  CGAffineTransform turn = track.preferredTransform;
  pane.turn = CGAffineTransformMake(turn.a, -turn.b, -turn.c, turn.d, 0, 0);
  pane.reader = [AVAssetReader assetReaderWithAsset:film error:nil];
  pane.frames = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:track outputSettings:@{(id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA)}];
  pane.frames.alwaysCopiesSampleData = NO;
  [pane.reader addOutput:pane.frames];
  if (![pane.reader startReading]) return nil;
  [pane take];
  pane.shown = pane.next.image;
  return pane.shown ? pane : nil;
}

- (Frame *)later:(NSUInteger)index {
  while (self.later.count <= index) {
    CMSampleBufferRef sample = [self.frames copyNextSampleBuffer];
    if (!sample) return nil;
    CVImageBufferRef pixels = CMSampleBufferGetImageBuffer(sample);
    if (pixels) {
      Frame *frame = [Frame new];
      frame.image = [CIImage imageWithCVImageBuffer:pixels];
      frame.at = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sample));
      frame.isBlack = isBlack(pixels);
      [self.later addObject:frame];
    }
    CFRelease(sample);
  }
  return self.later[index];
}

- (void)take {
  Frame *first = [self later:0];
  if (first.isBlack && !self.next.isBlack) {
    NSUInteger count = 1;
    while ([self later:count].isBlack && self.later[count].at - first.at <= Flash) count++;
    Frame *after = [self later:count];
    if (after && !after.isBlack && after.at - first.at <= Flash) [self.later removeObjectsInRange:NSMakeRange(0, count)];
  }
  self.next = [self later:0];
  if (self.next) [self.later removeObjectAtIndex:0];
}

- (double)sourceAt:(double)time {
  double source = -1;
  for (NSArray *span in self.spans) {
    double from = [span[0] doubleValue], to = [span[1] doubleValue];
    if (time < from) break;
    source = [span[2] doubleValue] + (time < to ? (time - from) / (to - from) : 1) * ([span[3] doubleValue] - [span[2] doubleValue]);
  }
  return source;
}

- (BOOL)moveTo:(double)time {
  double source = [self sourceAt:time];
  BOOL isNew = self.isOn != (source >= 0);
  self.isOn = source >= 0;
  for (; self.next && self.next.at <= source; isNew = YES) {
    self.shown = self.next.image;
    [self take];
  }
  return isNew;
}

- (BOOL)isTouchedAt:(double)time {
  for (NSArray *touch in self.touches)
    if (time >= [touch[0] doubleValue] && time < [touch[0] doubleValue] + Pulse) return YES;
  return NO;
}

- (CIImage *)on:(CIImage *)page high:(double)high at:(double)time finger:(CIImage *)finger {
  if (!self.isOn) return page;
  CIImage *upright = [self.shown imageByApplyingTransform:self.turn];
  if (self.crop) {
    CGRect part = rectOf(self.crop), whole = upright.extent;
    upright = [upright imageByCroppingToRect:CGRectMake(whole.origin.x + part.origin.x, CGRectGetMaxY(whole) - CGRectGetMaxY(part), part.size.width, part.size.height)];
  }
  CGRect from = upright.extent, to = self.frame;
  CGAffineTransform place = CGAffineTransformMakeTranslation(to.origin.x, high - to.origin.y - to.size.height);
  place = CGAffineTransformScale(place, to.size.width / from.size.width, to.size.height / from.size.height);
  place = CGAffineTransformTranslate(place, -from.origin.x, -from.origin.y);
  CIImage *all = [[upright imageByApplyingTransform:place highQualityDownsample:YES] imageByCompositingOverImage:page];
  for (NSArray *touch in self.touches) {
    double age = time - [touch[0] doubleValue], lasts = [touch[3] boolValue] ? Trail : Pulse;
    if (age < 0 || age >= lasts) continue;
    double share = age / lasts, wide = MIN(to.size.width, to.size.height) * ([touch[3] boolValue] ? 0.07 : 0.09 + 0.09 * share);
    double x = to.origin.x + [touch[1] doubleValue] * to.size.width, y = to.origin.y + [touch[2] doubleValue] * to.size.height;
    CGAffineTransform spot = CGAffineTransformScale(CGAffineTransformMakeTranslation(x - wide / 2, high - y - wide / 2), wide / finger.extent.size.width, wide / finger.extent.size.height);
    CIImage *mark = [[finger imageByApplyingTransform:spot] imageByApplyingFilter:@"CIColorMatrix" withInputParameters:@{@"inputAVector": [CIVector vectorWithX:0 Y:0 Z:0 W:(1 - share) * 0.75]}];
    all = [mark imageByCompositingOverImage:all];
  }
  return all;
}
@end

static CIImage *coverOf(NSDictionary *plan, CGSize size) {
  return drawn(size, ^(CGContextRef context) {
    [colorOf(plan[@"ground"]) setFill];
    CGContextFillRect(context, CGRectMake(0, 0, size.width, size.height));
    for (NSDictionary *pane in plan[@"panes"]) {
      CGRect frame = rectOf(pane[@"frame"]);
      double radius = [pane[@"radius"] doubleValue];
      CGPathRef hole = CGPathCreateWithRoundedRect(frame, radius, radius, NULL);
      CGContextSetBlendMode(context, kCGBlendModeClear);
      CGContextAddPath(context, hole);
      CGContextFillPath(context);
      CGContextSetBlendMode(context, kCGBlendModeNormal);
      [colorOf(plan[@"line"]) setStroke];
      CGContextSetLineWidth(context, 3);
      CGContextAddPath(context, hole);
      CGContextStrokePath(context);
      CGPathRelease(hole);
    }
    for (NSDictionary *text in plan[@"titles"]) say(text[@"text"], rectOf(text[@"place"]), [text[@"size"] doubleValue], plan[@"ink"], YES);
  });
}

static NSArray *momentsOf(NSArray *panes, NSDictionary *plan, double length, double rate) {
  NSMutableSet *all = [NSMutableSet setWithObject:@0];
  void (^add)(double) = ^(double time) {
    if (time >= 0 && time < length) [all addObject:@(floor(time * rate))];
  };
  for (NSDictionary *caption in plan[@"captions"])
    for (NSArray *text in caption[@"texts"]) add([text[0] doubleValue]);
  for (double time = 0; time < length; time += Longest) add(time);
  for (Pane *pane in panes) {
    for (NSArray *span in pane.spans)
      for (double time = [span[0] doubleValue]; time < [span[1] doubleValue]; time += 1 / rate) add(time);
    for (NSArray *touch in pane.touches)
      for (double age = 0; age <= Pulse + 1 / rate; age += 1 / rate) add([touch[0] doubleValue] + age);
  }
  return [all.allObjects sortedArrayUsingSelector:@selector(compare:)];
}

static NSArray *saidAt(NSArray *captions, double time) {
  NSMutableArray *all = [NSMutableArray array];
  for (NSDictionary *caption in captions) {
    NSString *now = @"";
    for (NSArray *text in caption[@"texts"])
      if (time >= [text[0] doubleValue]) now = text[1];
    [all addObject:now];
  }
  return all;
}

static NSString *made(NSDictionary *plan) {
  CGSize size = CGSizeMake([plan[@"size"][0] doubleValue], [plan[@"size"][1] doubleValue]);
  double length = [plan[@"length"] doubleValue], rate = [plan[@"rate"] doubleValue];
  NSURL *place = [NSURL fileURLWithPath:plan[@"out"]];
  [NSFileManager.defaultManager removeItemAtURL:place error:nil];
  NSMutableArray *panes = [NSMutableArray array];
  for (NSDictionary *given in plan[@"panes"]) {
    Pane *pane = [Pane of:given];
    if (!pane) return [NSString stringWithFormat:@"%@ has no picture in it", [given[@"file"] lastPathComponent]];
    [panes addObject:pane];
  }
  AVAssetWriter *writer = [AVAssetWriter assetWriterWithURL:place fileType:AVFileTypeMPEG4 error:nil];
  writer.shouldOptimizeForNetworkUse = YES;
  AVAssetWriterInput *input = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo outputSettings:@{
    AVVideoCodecKey: AVVideoCodecTypeH264,
    AVVideoWidthKey: @(size.width),
    AVVideoHeightKey: @(size.height),
    AVVideoColorPropertiesKey: @{AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2, AVVideoTransferFunctionKey: AVVideoTransferFunction_IEC_sRGB, AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2},
    AVVideoCompressionPropertiesKey: @{AVVideoAverageBitRateKey: @(size.width * size.height * Bits), AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel, AVVideoMaxKeyFrameIntervalDurationKey: @4},
  }];
  AVAssetWriterInputPixelBufferAdaptor *pixels = [AVAssetWriterInputPixelBufferAdaptor assetWriterInputPixelBufferAdaptorWithAssetWriterInput:input sourcePixelBufferAttributes:@{
    (id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA), (id)kCVPixelBufferWidthKey: @(size.width), (id)kCVPixelBufferHeightKey: @(size.height), (id)kCVPixelBufferIOSurfacePropertiesKey: @{},
  }];
  [writer addInput:input];
  if (![writer startWriting]) return writer.error.localizedDescription ?: @"no film could be begun";
  [writer startSessionAtSourceTime:kCMTimeZero];
  CIImage *ground = [[CIImage imageWithColor:[[CIColor alloc] initWithColor:colorOf(plan[@"ground"])]] imageByCroppingToRect:CGRectMake(0, 0, size.width, size.height)];
  CIImage *cover = coverOf(plan, size);
  CIImage *finger = drawn(CGSizeMake(200, 200), ^(CGContextRef context) {
    [[colorOf(plan[@"mark"]) colorWithAlphaComponent:0.55] setFill];
    CGContextFillEllipseInRect(context, CGRectMake(12, 12, 176, 176));
    [colorOf(plan[@"mark"]) setStroke];
    CGContextSetLineWidth(context, 12);
    CGContextStrokeEllipseInRect(context, CGRectMake(12, 12, 176, 176));
  });
  NSString *spoken = nil;
  CIImage *caption = nil;
  BOOL wasTouched = NO;
  double last = -1;
  NSUInteger frames = 0;
  for (NSNumber *moment in momentsOf(panes, plan, length, rate)) {
    @autoreleasepool {
      double time = moment.doubleValue / rate;
      BOOL isNew = last < 0 || time - last >= Longest - 0.001, isTouched = NO;
      for (Pane *pane in panes) {
        isNew = [pane moveTo:time] || isNew;
        isTouched = [pane isTouchedAt:time] || isTouched;
      }
      NSArray *now = saidAt(plan[@"captions"], time + 0.5 / rate);
      NSString *said = [now componentsJoinedByString:@"\n"];
      if (!isNew && !isTouched && !wasTouched && [said isEqual:spoken]) continue;
      if (![said isEqual:spoken]) {
        caption = drawn(size, ^(CGContextRef context) {
          [now enumerateObjectsUsingBlock:^(NSString *text, NSUInteger index, BOOL *stop) {
            say(text, rectOf(plan[@"captions"][index][@"place"]), [plan[@"caption size"] doubleValue], plan[@"ink"], NO);
          }];
        });
        spoken = said;
      }
      wasTouched = isTouched;
      last = time;
      CIImage *page = ground;
      for (Pane *pane in panes) page = [pane on:page high:size.height at:time finger:finger];
      page = [cover imageByCompositingOverImage:page];
      if (caption) page = [caption imageByCompositingOverImage:page];
      while (!input.readyForMoreMediaData && writer.status == AVAssetWriterStatusWriting) usleep(2000);
      CVPixelBufferRef sheet = NULL;
      if (CVPixelBufferPoolCreatePixelBuffer(NULL, pixels.pixelBufferPool, &sheet) != kCVReturnSuccess) return @"there was no room for a picture";
      [painter render:page toCVPixelBuffer:sheet bounds:CGRectMake(0, 0, size.width, size.height) colorSpace:colors];
      BOOL isKept = [pixels appendPixelBuffer:sheet withPresentationTime:CMTimeMakeWithSeconds(time, Clock)];
      CVPixelBufferRelease(sheet);
      if (!isKept) return writer.error.localizedDescription ?: @"a picture was not taken";
      frames++;
    }
  }
  [input markAsFinished];
  [writer endSessionAtSourceTime:CMTimeMakeWithSeconds(length, Clock)];
  dispatch_semaphore_t written = dispatch_semaphore_create(0);
  [writer finishWritingWithCompletionHandler:^{ dispatch_semaphore_signal(written); }];
  dispatch_semaphore_wait(written, DISPATCH_TIME_FOREVER);
  if (writer.status != AVAssetWriterStatusCompleted) return writer.error.localizedDescription ?: @"the film was not finished";
  printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:@{@"frames": @(frames)} options:0 error:nil] encoding:NSUTF8StringEncoding].UTF8String);
  return nil;
}

int main(int count, const char *values[]) {
  @autoreleasepool {
    if (count < 2) return 1;
    colors = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    painter = [CIContext contextWithOptions:@{kCIContextCacheIntermediates: @NO}];
    NSDictionary *plan = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(values[1])] options:0 error:nil];
    NSString *problem = plan ? made(plan) : @"the plan could not be read";
    if (problem) fprintf(stderr, "%s\n", problem.UTF8String);
    return problem ? 1 : 0;
  }
}
