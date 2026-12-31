#import <AppKit/AppKit.h>
#import <dlfcn.h>
#import <libproc.h>

typedef void *(*TouchBuilder)(CGPoint *, CGPoint *, uint64_t, uint64_t, uint64_t, CGSize);
typedef void *(*KeyBuilder)(uint32_t, uint32_t);

@interface NSObject (Private)
+ (id)sharedServiceContextForDeveloperDir:(NSString *)folder error:(NSError **)error;
+ (id)sharedInstance;
+ (id)emptyResponse;
- (id)defaultDeviceSetWithError:(NSError **)error;
- (NSArray *)devices;
- (NSUUID *)UDID;
- (id)deviceType;
- (CGSize)mainScreenSize;
- (float)mainScreenScale;
- (void)sendAccessibilityRequestAsync:(id)request completionQueue:(dispatch_queue_t)queue completionHandler:(void (^)(id))handler;
- (void)setBridgeTokenDelegate:(id)delegate;
- (void)setBridgeDelegateToken:(NSString *)token;
- (id)frontmostApplicationWithDisplayId:(uint32_t)display bridgeDelegateToken:(NSString *)token;
- (id)objectAtPoint:(CGPoint)point displayId:(uint32_t)display bridgeDelegateToken:(NSString *)token;
- (id)translationApplicationObjectForPid:(pid_t)pid;
- (id)macPlatformElementFromTranslation:(id)translation;
- (id)accessibilityMultipleAttributes:(NSArray *)names;
- (id)translation;
- (pid_t)pid;
- (id)initWithDevice:(id)device error:(NSError **)error;
- (void)sendWithMessage:(void *)message freeWhenDone:(BOOL)freeing completionQueue:(dispatch_queue_t)queue completion:(void (^)(NSError *))completion;
@end

static NSString *const Token = @"flutter-knowledge";
static const NSUInteger MostKnown = 5000;
static const int Deepest = 40;
static const uint64_t Down = 1, Up = 2, Moved = 6, Digitizer = 0x32;
static const size_t AcrossAt = 0x3c, DownAt = 0x44;

@interface Bridge : NSObject
@property(strong) id device;
@property BOOL isLate;
@end

@implementation Bridge
- (id (^)(id))accessibilityTranslationDelegateBridgeCallbackWithToken:(NSString *)token {
  return ^id(id request) {
    if (self.isLate) return [NSClassFromString(@"AXPTranslatorResponse") emptyResponse];
    dispatch_semaphore_t answered = dispatch_semaphore_create(0);
    __block id answer = nil;
    [self.device sendAccessibilityRequestAsync:request
                               completionQueue:dispatch_get_global_queue(QOS_CLASS_USER_INTERACTIVE, 0)
                             completionHandler:^(id response) {
                               answer = response;
                               dispatch_semaphore_signal(answered);
                             }];
    self.isLate = dispatch_semaphore_wait(answered, dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC)) != 0;
    return answer ?: [NSClassFromString(@"AXPTranslatorResponse") emptyResponse];
  };
}

- (CGRect)accessibilityTranslationConvertPlatformFrameToSystem:(CGRect)frame withToken:(NSString *)token {
  return frame;
}

- (id)accessibilityTranslationRootParentWithToken:(NSString *)token {
  return nil;
}
@end

static Bridge *bridge;
static id translator;
static id fingers;
static TouchBuilder buildTouch;
static KeyBuilder buildKey;
static NSMutableOrderedSet *known;
static NSUInteger forgotten;
static BOOL misfits;

static NSAccessibilityElement *elementOf(id translation) {
  if (!translation) return nil;
  [translation setBridgeDelegateToken:Token];
  return [translator macPlatformElementFromTranslation:translation];
}

static NSString *processOf(pid_t pid) {
  char path[PROC_PIDPATHINFO_MAXSIZE] = "";
  proc_pidpath(pid, path, sizeof(path));
  return @(path).lastPathComponent;
}

static NSArray *numbers(CGFloat one, CGFloat other) {
  return @[@(isfinite(one) ? one : 0), @(isfinite(other) ? other : 0)];
}

static NSString *textOf(id value) {
  NSString *text = [value description] ?: @"";
  return [[NSString alloc] initWithData:[text dataUsingEncoding:NSUTF8StringEncoding allowLossyConversion:YES] encoding:NSUTF8StringEncoding] ?: @"";
}

static NSNumber *keyOf(id translation) {
  if (known.count > MostKnown) {
    forgotten += known.count;
    [known removeAllObjects];
  }
  [known addObject:translation];
  return @(forgotten + [known indexOfObject:translation]);
}

static NSDictionary *told(NSAccessibilityElement *element, NSArray **children) {
  static NSArray *names;
  names = names ?: @[@"AXRole", @"AXSubrole", @"AXDescription", @"AXValue", @"AXPlaceholderValue", @"AXIdentifier", @"AXPosition", @"AXSize", @"AXActivationPoint", @"AXEnabled", @"AXSelected", @"AXFocused", @"AXChildren"];
  NSDictionary *facts = [(id)element accessibilityMultipleAttributes:names];
  CGPoint place = [facts[@"AXPosition"] pointValue], point = [facts[@"AXActivationPoint"] pointValue];
  CGSize size = [facts[@"AXSize"] sizeValue];
  id translation = [(id)element translation];
  if (children) *children = facts[@"AXChildren"] ?: @[];
  return @{
    @"key": keyOf(translation),
    @"pid": @([translation pid]),
    @"process": processOf([translation pid]),
    @"role": textOf(facts[@"AXRole"]),
    @"subrole": textOf(facts[@"AXSubrole"]),
    @"label": textOf(facts[@"AXDescription"]),
    @"value": textOf(facts[@"AXValue"]),
    @"hint": textOf(facts[@"AXPlaceholderValue"]),
    @"name": textOf(facts[@"AXIdentifier"]),
    @"enabled": @(!facts[@"AXEnabled"] || [facts[@"AXEnabled"] boolValue]),
    @"selected": @([facts[@"AXSelected"] boolValue]),
    @"focused": @([facts[@"AXFocused"] boolValue]),
    @"frame": [numbers(place.x, place.y) arrayByAddingObjectsFromArray:numbers(size.width, size.height)],
    @"point": numbers(point.x, point.y),
    @"children": @([facts[@"AXChildren"] count]),
  };
}

static void walk(NSAccessibilityElement *element, NSMutableArray *all, int depth, int deepest) {
  NSArray *children = nil;
  NSMutableDictionary *own = [told(element, &children) mutableCopy];
  own[@"depth"] = @(depth);
  [all addObject:own];
  if (depth == deepest) return;
  for (id child in children) {
    [[child translation] setBridgeDelegateToken:Token];
    walk(child, all, depth + 1, deepest);
  }
}

static NSArray *childrenOf(NSAccessibilityElement *element) {
  NSArray *children = element.accessibilityChildren ?: @[];
  for (id child in children) [[child translation] setBridgeDelegateToken:Token];
  return children;
}

static pid_t phoneOf(pid_t app) {
  struct proc_bsdinfo facts;
  if (proc_pidinfo(app, PROC_PIDTBSDINFO, 0, &facts, sizeof(facts)) != sizeof(facts)) return 0;
  pid_t pids[2048];
  int count = proc_listchildpids(facts.pbi_ppid, pids, sizeof(pids));
  for (int index = 0; index < count; index++)
    if ([processOf(pids[index]) isEqual:@"SpringBoard"]) return pids[index];
  return 0;
}

static NSAccessibilityElement *applicationAt(pid_t pid) {
  return elementOf([translator translationApplicationObjectForPid:pid]);
}

static NSAccessibilityElement *frontOne(pid_t app) {
  NSAccessibilityElement *element = elementOf([translator frontmostApplicationWithDisplayId:0 bridgeDelegateToken:Token]);
  if (element && [[(id)element translation] pid] > 0) return element;
  NSAccessibilityElement *phone = applicationAt(phoneOf(app));
  for (NSAccessibilityElement *child in childrenOf(phone))
    if ([child.accessibilityRole isEqual:NSAccessibilityButtonRole] && ![child.accessibilityIdentifier isEqual:@"breadcrumb"]) return phone;
  return app > 0 ? applicationAt(app) : nil;
}

static NSDictionary *front(pid_t app) {
  NSAccessibilityElement *element = frontOne(app);
  if (!element) return @{};
  pid_t pid = [[(id)element translation] pid];
  NSArray *children = childrenOf(element);
  NSMutableArray *all = [NSMutableArray array];
  if (pid != app || children.count == 1)
    for (id child in children) [all addObject:told(child, nil)];
  return @{@"pid": @(pid), @"process": processOf(pid), @"count": @(children.count), @"elements": all};
}

static NSDictionary *trees(NSArray *pids) {
  NSMutableArray *all = [NSMutableArray array];
  for (NSNumber *pid in pids) {
    NSAccessibilityElement *element = applicationAt(pid.intValue);
    if (element) walk(element, all, 0, Deepest);
  }
  return @{@"elements": all};
}

static NSDictionary *at(NSArray *points) {
  NSMutableArray *hits = [NSMutableArray array];
  NSMutableDictionary *all = [NSMutableDictionary dictionary];
  for (NSArray *point in points) {
    id hit = [translator objectAtPoint:CGPointMake([point[0] doubleValue], [point[1] doubleValue]) displayId:0 bridgeDelegateToken:Token];
    if (!hit) {
      [hits addObject:[NSNull null]];
      continue;
    }
    NSNumber *key = keyOf(hit);
    [hits addObject:key];
    if (!all[key]) all[key] = told(elementOf(hit), nil);
  }
  return @{@"hits": hits, @"elements": all.allValues};
}

static BOOL sendTouch(CGPoint share, uint64_t kind) {
  void *message = buildTouch(&share, NULL, Digitizer, kind, 0, CGSizeMake(1, 1));
  if (!message) return YES;
  double across = 0, down = 0;
  memcpy(&across, (char *)message + AcrossAt, sizeof(double));
  memcpy(&down, (char *)message + DownAt, sizeof(double));
  if (fabs(across - share.x) > 0.0001 || fabs(down - share.y) > 0.0001) {
    free(message);
    misfits = YES;
    return NO;
  }
  dispatch_semaphore_t sent = dispatch_semaphore_create(0);
  __block BOOL isSent = NO;
  [fingers sendWithMessage:message
              freeWhenDone:YES
           completionQueue:dispatch_get_global_queue(QOS_CLASS_USER_INTERACTIVE, 0)
                completion:^(NSError *error) {
                  isSent = error == nil;
                  dispatch_semaphore_signal(sent);
                }];
  dispatch_semaphore_wait(sent, dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC));
  return isSent;
}

static BOOL canTouch(void) {
  return fingers && buildTouch && !misfits;
}

static BOOL touch(NSArray *shares) {
  if (!canTouch()) return NO;
  BOOL isSent = YES;
  for (NSUInteger index = 0; index < shares.count && isSent; index++) {
    NSArray *share = shares[index];
    usleep([share[2] doubleValue] * 1000);
    isSent = sendTouch(CGPointMake([share[0] doubleValue], [share[1] doubleValue]), index == 0 ? Down : index == shares.count - 1 ? Up : Moved);
  }
  return isSent;
}

static NSAccessibilityElement *elementFor(NSNumber *key) {
  NSUInteger index = key.unsignedIntegerValue - forgotten;
  return key.unsignedIntegerValue >= forgotten && index < known.count ? elementOf(known[index]) : nil;
}

static BOOL pressKey(uint32_t usage) {
  if (!fingers || !buildKey) return NO;
  for (uint32_t direction = Down; direction <= Up; direction++) {
    void *message = buildKey(usage, direction);
    if (!message) return NO;
    [fingers sendWithMessage:message freeWhenDone:YES completionQueue:nil completion:nil];
    usleep(40000);
  }
  return YES;
}

static NSDictionary *answer(NSDictionary *asked) {
  NSString *what = asked[@"do"];
  if ([what isEqual:@"front"]) return front([asked[@"app"] intValue]);
  if ([what isEqual:@"trees"]) return trees(asked[@"pids"]);
  if ([what isEqual:@"at"]) return at(asked[@"points"]);
  if ([what isEqual:@"touch"]) {
    BOOL isDone = touch(asked[@"shares"]);
    return @{@"done": @(isDone), @"touches": @(canTouch())};
  }
  if ([what isEqual:@"key"]) return @{@"done": @(pressKey([asked[@"usage"] unsignedIntValue]))};
  NSAccessibilityElement *element = elementFor(asked[@"key"]);
  if ([what isEqual:@"press"]) return @{@"done": @([element accessibilityPerformPress])};
  if (![what isEqual:@"type"]) return @{@"error": @"unknown"};
  [(id)element accessibilitySetValue:asked[@"text"] forAttribute:NSAccessibilityValueAttribute];
  return @{@"value": textOf(element.accessibilityValue)};
}

static void findFingers(NSString *developer) {
  for (NSString *place in @[@"../SharedFrameworks", @"Library/PrivateFrameworks"]) {
    NSString *file = [[developer stringByAppendingPathComponent:place] stringByAppendingPathComponent:@"SimulatorKit.framework/SimulatorKit"];
    void *kit = dlopen(file.fileSystemRepresentation, RTLD_NOW);
    if (!kit) continue;
    buildTouch = (TouchBuilder)dlsym(kit, "IndigoHIDMessageForMouseNSEvent");
    buildKey = (KeyBuilder)dlsym(kit, "IndigoHIDMessageForKeyboardArbitrary");
    fingers = [[NSClassFromString(@"SimulatorKit.SimDeviceLegacyHIDClient") alloc] initWithDevice:bridge.device error:nil];
    return;
  }
}

static BOOL start(NSString *developer, NSString *id) {
  dlopen("/System/Library/PrivateFrameworks/AccessibilityPlatformTranslation.framework/AccessibilityPlatformTranslation", RTLD_NOW);
  dlopen("/Library/Developer/PrivateFrameworks/CoreSimulator.framework/CoreSimulator", RTLD_NOW);
  NSObject *context = [NSClassFromString(@"SimServiceContext") sharedServiceContextForDeveloperDir:developer error:nil];
  bridge = [Bridge new];
  known = [NSMutableOrderedSet orderedSet];
  for (NSObject *device in [[context defaultDeviceSetWithError:nil] devices]) {
    if ([[[device UDID] UUIDString] isEqual:id]) bridge.device = device;
  }
  translator = [NSClassFromString(@"AXPTranslator") sharedInstance];
  if (!bridge.device || !translator) return NO;
  [translator setBridgeTokenDelegate:bridge];
  @try {
    findFingers(developer);
  } @catch (NSException *problem) {
    fingers = nil;
  }
  return YES;
}

static void say(NSDictionary *reply) {
  NSData *data = [NSJSONSerialization isValidJSONObject:reply] ? [NSJSONSerialization dataWithJSONObject:reply options:0 error:nil] : nil;
  if (!data) data = [[NSString stringWithFormat:@"{\"id\":%@,\"elements\":[]}", reply[@"id"] ?: @0] dataUsingEncoding:NSUTF8StringEncoding];
  fwrite(data.bytes, 1, data.length, stdout);
  fputc('\n', stdout);
  fflush(stdout);
}

int main(int count, const char *values[]) {
  @autoreleasepool {
    if (count < 3 || !start(@(values[1]), @(values[2]))) return 1;
    CGSize screen = [[bridge.device deviceType] mainScreenSize];
    float scale = [[bridge.device deviceType] mainScreenScale];
    say(@{@"ready": @YES, @"screen": @[@(screen.width / scale), @(screen.height / scale)]});
    char *line = NULL;
    size_t size = 0;
    while (getline(&line, &size, stdin) > 0) {
      @autoreleasepool {
        NSDictionary *asked = [NSJSONSerialization JSONObjectWithData:[@(line) dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        NSMutableDictionary *reply = [NSMutableDictionary dictionary];
        bridge.isLate = NO;
        @try {
          [reply addEntriesFromDictionary:answer(asked)];
        } @catch (NSException *problem) {
          reply[@"error"] = problem.reason ?: problem.name;
        }
        reply[@"id"] = asked[@"id"] ?: @0;
        say(reply);
      }
    }
  }
  return 0;
}
