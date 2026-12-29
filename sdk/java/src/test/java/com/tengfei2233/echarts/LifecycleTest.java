package com.tengfei2233.echarts;

import java.net.URL;
import java.net.URLClassLoader;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class LifecycleTest {
    private static final String JSON = "{\"title\":{\"text\":\"loader-ok\"}}";

    @Test void restartAndPreheatBothModes() {
        ECharts.warmup(false);
        ECharts.warmup(true);
        assertTrue(ECharts.renderSvg(JSON).contains("loader-ok"));
        ECharts.shutdown();
        ECharts.shutdown();
        assertTrue(ECharts.renderSvg(JSON).contains("loader-ok"));
        ECharts.shutdown();
    }

    @Test void asyncScriptRejectedAndCloseIsFinalForAnInstance() {
        Engine e = new Engine(1, 8, 32, "");
        try {
            e.warmup(true);
            RenderException ex = assertThrows(RenderException.class, () ->
                    e.renderTrustedJs("(()=>{Promise.resolve().then(()=>1);return {}})()"));
            assertEquals(2, ex.getCode());
            assertTrue(e.renderSvg(JSON).contains("loader-ok"));
        } finally {
            e.close();
        }
        assertEquals(5, assertThrows(RenderException.class, () -> e.warmup(false)).getCode());
    }

    @Test void overlappingDeploymentsCanBothLoadNativeCode() throws Exception {
        // 两个加载器不委托给应用加载器，且同时存活，覆盖热部署窗口。
        URL[] urls = {ECharts.class.getProtectionDomain().getCodeSource().getLocation()};
        try (URLClassLoader a = new URLClassLoader(urls, null);
             URLClassLoader b = new URLClassLoader(urls, null)) {
            Class<?> first = Class.forName(ECharts.class.getName(), true, a);
            Class<?> second = Class.forName(ECharts.class.getName(), true, b);
            try {
                for (Class<?> c : new Class<?>[]{first, second, first}) {
                    String svg = (String)c.getMethod("renderSvg", String.class).invoke(null, JSON);
                    assertTrue(svg.contains("loader-ok"));
                }
            } finally {
                first.getMethod("shutdown").invoke(null);
                second.getMethod("shutdown").invoke(null);
            }
        }
    }
}
