package com.tengfei2233.echarts;

import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicLong;

/**
 * 自建引擎的泄漏兜底。动作只捕获句柄，不能引用 Engine 本身。
 * 通过反射使用 Java 9 起提供的 Cleaner，允许同一份 JAR 在 Java 8 上加载。
 */
final class NativeCleanup {
    private static final Object CLEANER;
    private static final Method REGISTER;
    static {
        Object cleaner = null;
        Method register = null;
        try {
            Class<?> type = Class.forName("java.lang.ref.Cleaner");
            register = type.getMethod("register", Object.class, Runnable.class);
            cleaner = type.getMethod("create").invoke(null);
        } catch (ReflectiveOperationException | SecurityException unavailable) {
            // Java 8 或宿主限制反射时沿用独立的终结对象。
        }
        CLEANER = cleaner;
        REGISTER = register;
    }

    static class Handle implements Runnable {
        private final AtomicLong value;
        Handle(long id) { value = new AtomicLong(id); }

        long get() {
            long id = value.get();
            if (id == 0) throw new RenderException("5:engine closed");
            return id;
        }

        @Override public final void run() {
            long id = value.getAndSet(0);
            if (id != 0) Native.destroy(id);
        }
    }

    /** 只在没有 Cleaner 的运行环境下创建，不要依赖终结器的执行时间。 */
    private static final class LegacyHandle extends Handle {
        LegacyHandle(long id) { super(id); }
        @Override @SuppressWarnings({"deprecation", "removal"})
        protected void finalize() { run(); }
    }

    static Handle track(Engine owner, long id) {
        if (CLEANER != null) {
            Handle handle = new Handle(id);
            try {
                REGISTER.invoke(CLEANER, owner, handle);
                return handle;
            } catch (ReflectiveOperationException | SecurityException unavailable) {
                // 注册失败也要保留显式释放与回收兜底。
            }
        }
        return new LegacyHandle(id);
    }

    private NativeCleanup() {}
}
