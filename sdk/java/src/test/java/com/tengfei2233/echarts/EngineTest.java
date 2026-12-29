package com.tengfei2233.echarts;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import javax.imageio.ImageIO;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import static org.junit.jupiter.api.Assertions.*;

class EngineTest {
    private static final String OPTION = "{\"title\":{\"text\":\"月度销量\"},\"series\":[{\"type\":\"pie\",\"data\":[1,2]}]}";

    @Test void formatsAndFiles(@TempDir Path dir) throws Exception {
        assertTrue(ECharts.renderSvg(OPTION).contains("月度销量"));
        assertEquals(1280,ImageIO.read(new ByteArrayInputStream(ECharts.render(OPTION))).getWidth());
        Path file = dir.resolve("chart.jpg");
        ECharts.save(OPTION, file);
        assertEquals(720,ImageIO.read(file.toFile()).getHeight());
        assertEquals(2,ECharts.renderBatch(Arrays.asList(OPTION,OPTION),
                RenderOptions.builder().format(ImageFormat.SVG).build()).size());
    }

    @Test void trustedInputIsExplicit() throws IOException {
        try (Scanner scanner = new Scanner(getClass().getResourceAsStream("/gradient.js"),"UTF-8")) {
            String js = scanner.useDelimiter("\\A").next();
            assertEquals(1,assertThrows(RenderException.class,()->ECharts.render(js)).getCode());
            String svg = new String(ECharts.renderTrustedJs(js,RenderOptions.builder().width(640)
                    .height(360).format(ImageFormat.SVG).build()),StandardCharsets.UTF_8);
            assertTrue(svg.contains("linearGradient"));
            assertTrue(svg.contains("width=\"640\""));
        }
    }

    @Test void recoversAndCloses() {
        Engine e = new Engine(1,8,128,"");
        try (Engine ignored = e) {
            assertEquals(2,assertThrows(RenderException.class,()->e.renderTrustedJs("{oops:}")).getCode());
            assertTrue(e.renderSvg(OPTION).contains("月度销量"));
            assertThrows(RenderException.class,()->e.render(OPTION,RenderOptions.builder().height(-1).build()));
        }
        e.close();
        assertEquals(5,assertThrows(RenderException.class,()->e.render(OPTION)).getCode());
    }

    @Test void concurrentRequests() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(8);
        try {
            List<Future<String>> tasks = new ArrayList<>();
            for (int i=0;i<64;i++) {
                String title = "task-" + i + "-end";
                tasks.add(pool.submit(()->ECharts.renderSvg(OPTION.replace("月度销量",title))));
            }
            for (int i=0;i<tasks.size();i++) assertTrue(tasks.get(i).get().contains("task-"+i+"-end"));
        } finally { pool.shutdownNow(); }
    }
}
