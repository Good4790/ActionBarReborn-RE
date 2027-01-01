// ABRDockFix 2.0 —— 修复 ActionBar Reborn 1.1-2「键盘弹出时底部按钮随机不出现」
//
// 逆向结论（详见 docs/ActionBarReborn_1.1-2_逆向盘点.md）：
//   插件把自定义按钮挂进 UIKeyboardDockView 的唯一入口是 -setRightDockItem:。
//   它在该方法里自建 UIKeyboardDockItem → [item button] → setTag: → %orig。
//   **只有系统这次调用 setRightDockItem:，按钮才会被装上**。
//   键盘 framework 会缓存/复用 dock view，某些弹出路径不再调用该方法，
//   于是这一轮没有按钮；收起再展开（重新走一次配置）才出现 —— 即“随机不显示”。
//
// 2.0 相比 1.0.1 的改动（针对“偶发仍不出现 / 出现晚一拍”）：
//   1. 完成判据从「本次已回放过」改成「插件真的执行过 + 按钮确实在视图树上」。
//   2. 回放不再要求 rightDockItem 非空：插件 hook 忽略入参、自建 item，传 nil 也能装上
//      （1.0.1 在这里直接跳过，是残余偶发的主因）。
//   3. 多级重试（每 50ms 一次、最多 6 次）+ layoutSubviews 兜底，不再“回放一次就永不重试”。
//   4. 全程 NSTimer，不用 block：clang11 编 arm64e 的栈上 block isa 不做 pacda，
//      iOS16 FPAC 下 retain/release 会崩。
//   5. 日志多候选路径（/var/tmp → 容器 tmp → /tmp → App 目录），roothide 上也能落盘。

#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/runtime.h>

#import <substrate.h>

// 私有类声明：UIKit 无公开头文件，Logos 需要知道它是 UIView 子类
@interface UIKeyboardDockView : UIView
@end

static NSString *const kABRStateKey = @"abr.state";        // 每个 dock 的 ABRDockState
static NSString *const kABRPluginRanKey = @"abr.pluginRan";
static NSString *const kABRAttemptsKey = @"abr.attempts";
static NSString *const kABRTimerKey = @"abr.timer";

// ---------------------------------------------------------------- 日志
static void ABRLog(NSString *fmt, ...) {
    static NSString *path = nil;
    static BOOL inited = NO;
    if (!inited) {
        inited = YES;
        NSMutableArray *cands = [NSMutableArray arrayWithObjects:
            @"/var/tmp/abrdockfix.log",
            [NSTemporaryDirectory() stringByAppendingPathComponent:@"abrdockfix.log"],
            @"/tmp/abrdockfix.log", nil];
        NSString *bundle = [[NSBundle mainBundle] bundlePath];
        if (bundle) [cands addObject:[bundle stringByAppendingPathComponent:@"abrdockfix.log"]];
        for (NSString *p in cands) {
            if (!p) continue;
            if ([[NSFileManager defaultManager] isWritableFileAtPath:[p stringByDeletingLastPathComponent]]) {
                path = p;
                break;
            }
        }
    }
    va_list ap;
    va_start(ap, fmt);
    NSString *msg = [[NSString alloc] initWithFormat:fmt arguments:ap];
    va_end(ap);
    NSString *line = [NSString stringWithFormat:@"[%.3f] %@\n", CACurrentMediaTime(), msg];
    if (path) {
        FILE *f = fopen(path.UTF8String, "a");
        if (f) { fputs(line.UTF8String, f); fclose(f); return; }
    }
    NSLog(@"[ABRDockFix] %@", msg);
}

// ---------------------------------------------------------------- 状态（无静态 ObjC 类）
// 不用自定义 @interface/@implementation：clang11 编 arm64e 的静态类 isa 不做 pacda，
// iOS16 开 FPAC 后 %ctor 里第一次发消息就可能崩。这里改成运行期用
// objc_allocateClassPair 建类（元数据由 runtime 自己生成，天然合规），也不使用 block。
static id ABRGetRightDockItem(id dock) {
    SEL s = NSSelectorFromString(@"rightDockItem");
    if ([dock respondsToSelector:s]) {
        @try { return ((id (*)(id, SEL))objc_msgSend)(dock, s); } @catch (__unused NSException *e) {}
    }
    SEL s2 = NSSelectorFromString(@"_rightDockItem");
    if ([dock respondsToSelector:s2]) {
        @try { return ((id (*)(id, SEL))objc_msgSend)(dock, s2); } @catch (__unused NSException *e) {}
    }
    return nil;
}

// 判据：右侧 item 存在 → 它的 button 存在 → button 已挂进视图树
static BOOL ABRDockHasVisibleItem(id dock) {
    id item = ABRGetRightDockItem(dock);
    if (!item) return NO;
    id button = nil;
    SEL btnSel = NSSelectorFromString(@"button");
    if ([item respondsToSelector:btnSel]) {
        @try { button = ((id (*)(id, SEL))objc_msgSend)(item, btnSel); } @catch (__unused NSException *e) {}
    }
    if (!button || ![button isKindOfClass:[UIView class]]) return NO;
    UIView *v = (UIView *)button;
    return v.superview != nil || [v window] != nil;
}

static void ABRReplay(id dock, NSString *why) {
    if (!dock || ![dock isKindOfClass:[UIView class]] || ![dock window]) return;
    SEL setSel = NSSelectorFromString(@"setRightDockItem:");
    if (![dock respondsToSelector:setSel]) return;
    id item = ABRGetRightDockItem(dock);   // 允许 nil：插件 hook 忽略入参、自建 item
    @try {
        ((void (*)(id, SEL, id))objc_msgSend)(dock, setSel, item);
        ABRLog(@"replay(%@) dock=%p item=%p", why, dock, item);
    } @catch (NSException *e) {
        ABRLog(@"replay(%@) 抛异常: %@", why, e);
    }
}

static void ABRTick(id self, SEL _cmd, NSTimer *t) {
    id dock = t.userInfo;
    if (!dock || ![dock isKindOfClass:[UIView class]] || ![dock window]) {
        [t invalidate];
        return;
    }
    NSNumber *attemptsNum = objc_getAssociatedObject(dock, (__bridge const void *)kABRAttemptsKey);
    NSInteger attempts = attemptsNum ? attemptsNum.integerValue : 0;
    BOOL ran = [objc_getAssociatedObject(dock, (__bridge const void *)kABRPluginRanKey) boolValue];

    if (ran && ABRDockHasVisibleItem(dock)) {
        ABRLog(@"tick 完成：插件已执行且按钮在树上 dock=%p attempts=%ld", dock, (long)attempts);
        [t invalidate];
        return;
    }
    if (attempts < 6) {
        attempts += 1;
        objc_setAssociatedObject(dock, (__bridge const void *)kABRAttemptsKey, @(attempts),
                                 OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        ABRReplay(dock, [NSString stringWithFormat:@"tick#%ld ran=%d", (long)attempts, ran]);
        objc_setAssociatedObject(dock, (__bridge const void *)kABRPluginRanKey, @NO,
                                 OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    } else {
        ABRLog(@"tick 到顶：仍未见按钮 dock=%p", dock);
        [t invalidate];
    }
}

// 运行期建类：只做 NSTimer 的 target
static id ABRTimerTarget(void) {
    static id target = nil;
    if (target) return target;
    Class cls = objc_getClass("ABRDockTimer");
    if (!cls) {
        cls = objc_allocateClassPair([NSObject class], "ABRDockTimer", 0);
        class_addMethod(cls, @selector(tick:), (IMP)ABRTick, "v24@0:8@16");
        objc_registerClassPair(cls);
    }
    target = [[cls alloc] init];
    return target;
}

// ---------------------------------------------------------------- 调度
static void ABRScheduleReplay(id dock) {
    if (![dock isKindOfClass:[UIView class]]) return;
    NSTimer *cur = objc_getAssociatedObject(dock, (__bridge const void *)kABRTimerKey);
    if (cur && cur.isValid) return;                 // 本轮已在轮询
    objc_setAssociatedObject(dock, (__bridge const void *)kABRAttemptsKey, @0,
                             OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    NSTimer *t = [NSTimer timerWithTimeInterval:0.05
                                         target:ABRTimerTarget()
                                       selector:@selector(tick:)
                                       userInfo:dock
                                        repeats:YES];
    objc_setAssociatedObject(dock, (__bridge const void *)kABRTimerKey, t, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    [[NSRunLoop mainRunLoop] addTimer:t forMode:NSRunLoopCommonModes];
    ABRLog(@"schedule dock=%p", dock);
}

static void ABRCancel(id dock) {
    NSTimer *t = objc_getAssociatedObject(dock, (__bridge const void *)kABRTimerKey);
    if (t) { [t invalidate]; objc_setAssociatedObject(dock, (__bridge const void *)kABRTimerKey, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC); }
    objc_setAssociatedObject(dock, (__bridge const void *)kABRAttemptsKey, @0, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    objc_setAssociatedObject(dock, (__bridge const void *)kABRPluginRanKey, @NO, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}

// ===========================================================================
%hook UIKeyboardDockView

- (void)didMoveToWindow {
    %orig;
    if ([self window]) {
        ABRLog(@"didMoveToWindow 上屏 dock=%p", self);
        ABRScheduleReplay(self);
    } else {
        ABRCancel(self);                     // 收键盘：清状态，下次重新补
    }
}

- (void)didMoveToSuperview {
    %orig;
    if (self.superview && [self window]) ABRScheduleReplay(self);
}

// 布局兜底：不产生 didMoveToWindow 的路径也会重新布局
- (void)layoutSubviews {
    %orig;
    if (![self window]) return;
    if (ABRDockHasVisibleItem(self)) return;
    ABRScheduleReplay(self);
}

// 插件真正干活的方法：记录“它执行过”，作为完成判据的一半
- (void)setRightDockItem:(id)item {
    %orig;
    if ([self window]) {
        objc_setAssociatedObject(self, (__bridge const void *)kABRPluginRanKey, @YES,
                                 OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        ABRLog(@"setRightDockItem 已执行 dock=%p item=%p", self, item);
    }
}

// 系统配置 dock item 时补一次
- (void)_configureDockItem:(id)item {
    %orig;
    if ([self window] && !ABRDockHasVisibleItem(self)) ABRScheduleReplay(self);
}

- (void)dealloc {
    ABRCancel(self);
    %orig;
}

%end

// ---------------------------------------------------------------- 载入日志
__attribute__((constructor)) static void ABRDockFixInit(void) {
    ABRLog(@"ABRDockFix 2.0 已注入 pid=%d", getpid());
}
