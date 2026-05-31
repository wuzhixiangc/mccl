package com.mcclient;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ServerData;

import java.io.IOException;
import java.io.Reader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public final class BotOfflineClientLauncher {
    private static final int DEFAULT_PORT = 25565;
    private static final String VERSION = "1.21.11";

    private BotOfflineClientLauncher() {
    }

    public static String launch(String username) {
        PreparedLaunch prepared = prepare(username);
        if (!prepared.ready()) {
            return prepared.message();
        }
        return launch(prepared);
    }

    public static PreparedLaunch prepare(String username) {
        ServerEndpoint endpoint = currentEndpoint();
        if (endpoint == null) {
            return PreparedLaunch.error("§c请先进入一个多人服务器，再使用 /bot attach " + username);
        }
        return prepare(username, endpoint.host(), endpoint.port());
    }

    public static PreparedLaunch prepare(String username, String host, int port) {
        ServerEndpoint endpoint = new ServerEndpoint(host, port);
        Path gameDir = Path.of(System.getProperty("user.home"), "Library", "Application Support", "minecraft");
        Path versionDir = findVersionDir(gameDir);
        if (versionDir == null) {
            return PreparedLaunch.error("§c找不到 Minecraft " + VERSION + " 实例。§7这是有效版本，请先用启动器安装并运行一次。");
        }
        String versionId = versionDir.getFileName().toString();
        Path versionJson = versionDir.resolve(versionId + ".json");
        Path clientJar = versionDir.resolve(versionId + ".jar");
        if (!Files.isRegularFile(versionJson)) {
            return PreparedLaunch.error("§c找不到版本配置: " + versionJson);
        }
        if (!Files.isRegularFile(clientJar)) {
            return PreparedLaunch.error("§c找不到客户端 jar: " + clientJar + " §7请先用启动器运行一次 " + VERSION);
        }

        try {
            JsonObject version = readJson(versionJson);
            Path nativesDir = Files.createTempDirectory("mcclient-natives-" + safeName(username) + "-");
            extractNatives(version, gameDir, nativesDir);

            List<String> command = new ArrayList<>();
            command.add(javaExecutable());
            command.add("-XstartOnFirstThread");
            command.add("-Djava.library.path=" + nativesDir);
            command.add("-Djna.tmpdir=" + nativesDir);
            command.add("-Dorg.lwjgl.system.SharedLibraryExtractPath=" + nativesDir);
            command.add("-Dio.netty.native.workdir=" + nativesDir);
            command.add("-Dminecraft.launcher.brand=mcclient");
            command.add("-Dminecraft.launcher.version=1");
            command.add("-cp");
            command.add(classpath(version, gameDir, clientJar));
            command.add(version.get("mainClass").getAsString());
            command.add("--username");
            command.add(username);
            command.add("--version");
            command.add(versionId);
            command.add("--gameDir");
            command.add(gameDir.toString());
            command.add("--assetsDir");
            command.add(gameDir.resolve("assets").toString());
            command.add("--assetIndex");
            command.add(assetIndex(version));
            command.add("--uuid");
            command.add(offlineUuid(username).toString().replace("-", ""));
            command.add("--accessToken");
            command.add("0");
            command.add("--clientId");
            command.add("mcclient");
            command.add("--xuid");
            command.add("0");
            command.add("--userType");
            command.add("legacy");
            command.add("--versionType");
            command.add("release");
            command.add("--server");
            command.add(endpoint.host());
            command.add("--port");
            command.add(String.valueOf(endpoint.port()));
            command.add("--quickPlayMultiplayer");
            command.add(endpoint.host() + ":" + endpoint.port());

            Path logFile = gameDir.resolve("logs").resolve("mcclient-attach-" + safeName(username) + ".log");
            return new PreparedLaunch(true, username, endpoint, gameDir, command, logFile, "");
        } catch (Exception ex) {
            return PreparedLaunch.error("§c准备离线客户端失败: " + ex.getMessage());
        }
    }

    private static Path findVersionDir(Path gameDir) {
        Path versions = gameDir.resolve("versions");
        Path exact = versions.resolve(VERSION);
        if (Files.isDirectory(exact)) return exact;
        if (!Files.isDirectory(versions)) return null;
        try (var stream = Files.list(versions)) {
            return stream
                .filter(Files::isDirectory)
                .filter(path -> path.getFileName().toString().toLowerCase(Locale.ROOT).contains(VERSION))
                .max(Comparator.comparing(path -> path.getFileName().toString()))
                .orElse(null);
        } catch (IOException ex) {
            return null;
        }
    }

    public static String launch(PreparedLaunch prepared) {
        if (!prepared.ready()) {
            return prepared.message();
        }
        try {
            Files.createDirectories(prepared.logFile().getParent());
            Process process = new ProcessBuilder(prepared.command())
                .directory(prepared.gameDir().toFile())
                .redirectErrorStream(true)
                .redirectOutput(ProcessBuilder.Redirect.appendTo(prepared.logFile().toFile()))
                .start();
            monitorStartup(prepared, process);
            return "§a已启动离线客户端: §e" + prepared.username()
                + " §7-> " + prepared.endpoint().host() + ":" + prepared.endpoint().port()
                + " §8日志: " + prepared.logFile();
        } catch (Exception ex) {
            return "§c启动离线客户端失败: " + ex.getMessage();
        }
    }

    private static void monitorStartup(PreparedLaunch prepared, Process process) {
        Thread thread = new Thread(() -> {
            try {
                Thread.sleep(2500L);
                if (!process.isAlive()) {
                    BotManager.getInstance().sendFeedback("§c离线客户端很快退出了: §e" + prepared.username()
                        + " §7请查看日志 " + prepared.logFile());
                }
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            }
        }, "mcclient-offline-launch-" + prepared.username());
        thread.setDaemon(true);
        thread.start();
    }

    private static JsonObject readJson(Path path) throws IOException {
        try (Reader reader = Files.newBufferedReader(path)) {
            return JsonParser.parseReader(reader).getAsJsonObject();
        }
    }

    private static String classpath(JsonObject version, Path gameDir, Path clientJar) {
        List<String> entries = new ArrayList<>();
        JsonArray libraries = version.getAsJsonArray("libraries");
        for (JsonElement element : libraries) {
            JsonObject library = element.getAsJsonObject();
            if (!rulesAllow(library) || isNativeLibrary(library)) {
                continue;
            }
            Path path = artifactPath(library, gameDir);
            if (path != null && Files.isRegularFile(path)) {
                entries.add(path.toString());
            }
        }
        entries.add(clientJar.toString());
        return String.join(System.getProperty("path.separator"), entries);
    }

    private static void extractNatives(JsonObject version, Path gameDir, Path nativesDir) throws IOException {
        JsonArray libraries = version.getAsJsonArray("libraries");
        for (JsonElement element : libraries) {
            JsonObject library = element.getAsJsonObject();
            if (!rulesAllow(library) || !isNativeLibrary(library)) {
                continue;
            }
            Path jar = artifactPath(library, gameDir);
            if (jar == null || !Files.isRegularFile(jar)) {
                continue;
            }
            try (ZipInputStream zip = new ZipInputStream(Files.newInputStream(jar))) {
                ZipEntry entry = zip.getNextEntry();
                while (entry != null) {
                    String name = entry.getName();
                    if (!entry.isDirectory() && isNativeEntry(name)) {
                        Path out = nativesDir.resolve(Path.of(name).getFileName().toString());
                        Files.copy(zip, out, StandardCopyOption.REPLACE_EXISTING);
                    }
                    entry = zip.getNextEntry();
                }
            }
        }
    }

    private static Path artifactPath(JsonObject library, Path gameDir) {
        if (!library.has("downloads")) return null;
        JsonObject downloads = library.getAsJsonObject("downloads");
        if (!downloads.has("artifact")) return null;
        JsonObject artifact = downloads.getAsJsonObject("artifact");
        if (!artifact.has("path")) return null;
        return gameDir.resolve("libraries").resolve(artifact.get("path").getAsString());
    }

    private static boolean isNativeLibrary(JsonObject library) {
        if (!library.has("name")) return false;
        String name = library.get("name").getAsString().toLowerCase(Locale.ROOT);
        return name.contains(":natives-");
    }

    private static boolean isNativeEntry(String name) {
        return name.endsWith(".dylib") || name.endsWith(".jnilib") || name.endsWith(".so") || name.endsWith(".dll");
    }

    private static boolean rulesAllow(JsonObject object) {
        if (!object.has("rules")) return true;
        boolean allowed = false;
        for (JsonElement element : object.getAsJsonArray("rules")) {
            JsonObject rule = element.getAsJsonObject();
            if (!ruleMatches(rule)) {
                continue;
            }
            String action = rule.has("action") ? rule.get("action").getAsString() : "allow";
            allowed = "allow".equals(action);
        }
        return allowed;
    }

    private static boolean ruleMatches(JsonObject rule) {
        if (!rule.has("os")) return true;
        JsonObject os = rule.getAsJsonObject("os");
        if (os.has("name") && !"osx".equals(os.get("name").getAsString())) {
            return false;
        }
        if (os.has("arch")) {
            String required = os.get("arch").getAsString();
            String arch = System.getProperty("os.arch", "").toLowerCase(Locale.ROOT);
            if ("arm64".equals(required) || "aarch64".equals(required)) {
                return arch.contains("aarch64") || arch.contains("arm64");
            }
            return arch.contains(required);
        }
        return true;
    }

    private static String assetIndex(JsonObject version) {
        if (version.has("assetIndex")) {
            JsonObject assetIndex = version.getAsJsonObject("assetIndex");
            if (assetIndex.has("id")) return assetIndex.get("id").getAsString();
        }
        return version.has("assets") ? version.get("assets").getAsString() : VERSION;
    }

    private static String javaExecutable() {
        return Path.of(System.getProperty("java.home"), "bin", "java").toString();
    }

    private static UUID offlineUuid(String name) {
        return UUID.nameUUIDFromBytes(("OfflinePlayer:" + name).getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }

    private static String safeName(String name) {
        return name.replaceAll("[^A-Za-z0-9_.-]", "_");
    }

    private static ServerEndpoint currentEndpoint() {
        Minecraft client = Minecraft.getInstance();
        ServerData data = client.getCurrentServer();
        if (data == null || data.ip == null || data.ip.isBlank()) {
            return null;
        }
        return ServerEndpoint.parse(data.ip);
    }

    public record ServerEndpoint(String host, int port) {
        static ServerEndpoint parse(String raw) {
            String value = raw.trim();
            int colon = value.lastIndexOf(':');
            if (colon > 0 && colon < value.length() - 1) {
                try {
                    return new ServerEndpoint(value.substring(0, colon), Integer.parseInt(value.substring(colon + 1)));
                } catch (NumberFormatException ignored) {
                    return new ServerEndpoint(value, DEFAULT_PORT);
                }
            }
            return new ServerEndpoint(value, DEFAULT_PORT);
        }
    }

    public record PreparedLaunch(
        boolean ready,
        String username,
        ServerEndpoint endpoint,
        Path gameDir,
        List<String> command,
        Path logFile,
        String message
    ) {
        private static PreparedLaunch error(String message) {
            return new PreparedLaunch(false, "", null, null, List.of(), null, message);
        }
    }
}
