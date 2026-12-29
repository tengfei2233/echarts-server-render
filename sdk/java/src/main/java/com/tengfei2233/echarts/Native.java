package com.tengfei2233.echarts;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Locale;

/** JNI 入口。类名与本地导出符号绑定，不能被混淆或重定位。 */
final class Native {
    private Native() {}
    static {
        try { load(); }
        catch (IOException | NoSuchAlgorithmException e) {
            throw new ExceptionInInitializerError(e);
        }
    }

    private static String hash(Path file) throws IOException, NoSuchAlgorithmException {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream in = Files.newInputStream(file)) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = in.read(buffer)) != -1) digest.update(buffer, 0, n);
        }
        StringBuilder result = new StringBuilder();
        for (byte b : digest.digest()) result.append(String.format("%02x", b & 255));
        return result.toString();
    }

    /** 每个摘要对应不可变文件。临时文件与目标位于同一目录，避免并发启动时加载半份库。 */
    private static void load() throws IOException, NoSuchAlgorithmException {
        String arch = System.getProperty("os.arch");
        String os = System.getProperty("os.name").toLowerCase(Locale.ROOT);
        boolean windows = os.startsWith("windows");
        if ((!windows && !os.startsWith("linux")) ||
            (!arch.equals("amd64") && !arch.equals("x86_64"))) {
            throw new UnsupportedOperationException(os + "/" + arch);
        }
        String platform = windows ? "windows-x86_64" : "linux-x86_64";
        String lib = windows ? "esr_jni.dll" : "libesr_jni.so";
        String root = System.getProperty("echarts.cacheDir",
                Paths.get(System.getProperty("user.home"), ".cache", "echarts-server-render").toString());
        Path dir;
        try {
            dir = Files.createDirectories(Paths.get(root, "3.0.0", platform)).toAbsolutePath();
        } catch (IOException readOnlyHome) {
            // 容器用户目录可能只读，未指定覆盖路径时使用随机私有临时目录。
            if (System.getProperty("echarts.cacheDir") != null) throw readOnlyHome;
            dir = Files.createTempDirectory("echarts-").toAbsolutePath();
            dir.toFile().deleteOnExit();
        }
        String path = "/native/" + platform + "/" + lib;
        Path temp = Files.createTempFile(dir, "esr-", ".part");
        try (InputStream in = Native.class.getResourceAsStream(path)) {
            if (in == null) throw new IOException("Missing native resource " + path);
            Files.copy(in, temp, StandardCopyOption.REPLACE_EXISTING);
            String sha = hash(temp);
            Path dest = dir.resolve(sha + "-" + lib);
            if (!Files.exists(dest, LinkOption.NOFOLLOW_LINKS)) {
                try { Files.move(temp, dest, StandardCopyOption.ATOMIC_MOVE); }
                catch (FileAlreadyExistsException raced) { /* 另一个 JVM 先完成，仍须核验内容。 */ }
            }
            if (!Files.isRegularFile(dest, LinkOption.NOFOLLOW_LINKS) || !sha.equals(hash(dest))) {
                throw new IOException("Native digest mismatch " + dest);
            }
            if (!dir.startsWith(Paths.get(root).toAbsolutePath())) dest.toFile().deleteOnExit();
            try {
                System.load(dest.toString());
            } catch (UnsatisfiedLinkError collision) {
                // 热部署期间旧加载器可能仍然存活。JVM 不允许两个加载器同时拥有同一路径。
                // 复制到本加载器专属的临时文件，避免更改其他实例正在使用的缓存文件。
                if (!String.valueOf(collision.getMessage()).contains("already loaded in another classloader")) {
                    throw collision;
                }
                Path copy = Files.createTempFile(dir, "loader-", windows ? ".dll" : ".so");
                try {
                    Files.copy(dest, copy, StandardCopyOption.REPLACE_EXISTING);
                    if (!sha.equals(hash(copy))) throw new IOException("Native copy digest mismatch");
                    System.load(copy.toString());
                } finally {
                    // Linux 加载后即可解除文件名，Windows 可能直到库卸载后才允许删除。
                    try { Files.deleteIfExists(copy); }
                    catch (IOException inUse) { copy.toFile().deleteOnExit(); }
                }
            }
        } finally {
            Files.deleteIfExists(temp);
        }
    }

    static native long create(int workers, int queue, int memoryMiB, String fonts);
    static native void warmupWithOwner(long handle, Engine owner, boolean trusted);
    static native byte[] renderWithOwner(long handle, Engine owner, byte[] option, int width, int height, String format,
                                boolean trusted, int timeout, int quality, String theme, String background);
    static native void destroy(long handle);
}
