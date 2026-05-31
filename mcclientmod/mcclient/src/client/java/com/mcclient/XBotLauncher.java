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

public final class XBotLauncher {
    private static final int DEFAULT_PORT = 25565;
    private static final String MC_VERSION = "1.21.11";

    private XBotLauncher() {
    }

    public static LaunchResult launch(String name, int controlPort) {
        Endpoint endpoint = currentEndpoint();
        if (endpoint == null) {
            return LaunchResult.error("§c请先进入一个多人服务器，再使用 /xbot launch " + name);
        }
        Path gameDir = Path.of(System.getProperty("user.home"), "Library", "Application Support", "minecraft");
        Path versionDir = findFabricVersion(gameDir);
        if (versionDir == null) {
            return LaunchResult.error("§c找不到 Fabric " + MC_VERSION + " 实例。§7" + MC_VERSION + " 是有效版本，请先用启动器安装并运行一次。");
        }
        String versionId = versionDir.getFileName().toString();
        Path versionJson = versionDir.resolve(versionId + ".json");
        Path clientJar = versionDir.resolve(versionId + ".jar");
        if (!Files.isRegularFile(versionJson) || !Files.isRegularFile(clientJar)) {
            return LaunchResult.error("§cFabric 实例不完整: " + versionDir);
        }
        try {
            JsonObject version = readJson(versionJson);
            Path nativesDir = Files.createTempDirectory("mcclient-xbot-natives-" + safeName(name) + "-");
            extractNatives(version, gameDir, nativesDir);
            Path logFile = gameDir.resolve("logs").resolve("mcclient-xbot-" + safeName(name) + ".log");
            List<String> command = new ArrayList<>();
            command.add(javaExecutable());
            command.add("-XstartOnFirstThread");
            command.add("-Dmcclient.xbot=true");
            command.add("-Dmcclient.xbot.name=" + name);
            command.add("-Dmcclient.xbot.port=" + controlPort);
            command.add("-Djava.library.path=" + nativesDir);
            command.add("-Djna.tmpdir=" + nativesDir);
            command.add("-Dorg.lwjgl.system.SharedLibraryExtractPath=" + nativesDir);
            command.add("-Dio.netty.native.workdir=" + nativesDir);
            command.add("-Dminecraft.launcher.brand=mcclient-xbot");
            command.add("-Dminecraft.launcher.version=1");
            command.add("-cp");
            command.add(classpath(version, gameDir, clientJar));
            command.add(version.get("mainClass").getAsString());
            command.add("--username");
            command.add(name);
            command.add("--version");
            command.add(versionId);
            command.add("--gameDir");
            command.add(gameDir.toString());
            command.add("--assetsDir");
            command.add(gameDir.resolve("assets").toString());
            command.add("--assetIndex");
            command.add(assetIndex(version));
            command.add("--uuid");
            command.add(offlineUuid(name).toString().replace("-", ""));
            command.add("--accessToken");
            command.add("0");
            command.add("--clientId");
            command.add("mcclient-xbot");
            command.add("--xuid");
            command.add("0");
            command.add("--userType");
            command.add("legacy");
            command.add("--versionType");
            command.add("fabric");
            command.add("--quickPlayMultiplayer");
            command.add(endpoint.host() + ":" + endpoint.port());
            Files.createDirectories(logFile.getParent());
            Process process = new ProcessBuilder(command)
                .directory(gameDir.toFile())
                .redirectErrorStream(true)
                .redirectOutput(ProcessBuilder.Redirect.appendTo(logFile.toFile()))
                .start();
            return new LaunchResult(true, process, logFile, "§a已启动 xbot: §e" + name + " §7端口 " + controlPort + " §8日志: " + logFile);
        } catch (Exception ex) {
            return LaunchResult.error("§c启动 xbot 失败: " + ex.getMessage());
        }
    }

    private static Path findFabricVersion(Path gameDir) {
        Path versions = gameDir.resolve("versions");
        if (!Files.isDirectory(versions)) return null;
        try (var stream = Files.list(versions)) {
            return stream
                .filter(Files::isDirectory)
                .filter(path -> {
                    String name = path.getFileName().toString().toLowerCase(Locale.ROOT);
                    return name.contains("fabric") && name.contains(MC_VERSION);
                })
                .max(Comparator.comparing(path -> path.getFileName().toString()))
                .orElse(null);
        } catch (IOException ex) {
            return null;
        }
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
            if (!rulesAllow(library) || isNativeLibrary(library)) continue;
            Path path = artifactPath(library, gameDir);
            if (path != null && Files.isRegularFile(path)) entries.add(path.toString());
        }
        entries.add(clientJar.toString());
        return String.join(System.getProperty("path.separator"), entries);
    }

    private static void extractNatives(JsonObject version, Path gameDir, Path nativesDir) throws IOException {
        JsonArray libraries = version.getAsJsonArray("libraries");
        for (JsonElement element : libraries) {
            JsonObject library = element.getAsJsonObject();
            if (!rulesAllow(library) || !isNativeLibrary(library)) continue;
            Path jar = artifactPath(library, gameDir);
            if (jar == null || !Files.isRegularFile(jar)) continue;
            try (ZipInputStream zip = new ZipInputStream(Files.newInputStream(jar))) {
                ZipEntry entry = zip.getNextEntry();
                while (entry != null) {
                    String name = entry.getName();
                    if (!entry.isDirectory() && isNativeEntry(name)) {
                        Files.copy(zip, nativesDir.resolve(Path.of(name).getFileName().toString()), StandardCopyOption.REPLACE_EXISTING);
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
        return library.has("name") && library.get("name").getAsString().toLowerCase(Locale.ROOT).contains(":natives-");
    }

    private static boolean isNativeEntry(String name) {
        return name.endsWith(".dylib") || name.endsWith(".jnilib") || name.endsWith(".so") || name.endsWith(".dll");
    }

    private static boolean rulesAllow(JsonObject object) {
        if (!object.has("rules")) return true;
        boolean allowed = false;
        for (JsonElement element : object.getAsJsonArray("rules")) {
            JsonObject rule = element.getAsJsonObject();
            if (!ruleMatches(rule)) continue;
            String action = rule.has("action") ? rule.get("action").getAsString() : "allow";
            allowed = "allow".equals(action);
        }
        return allowed;
    }

    private static boolean ruleMatches(JsonObject rule) {
        if (!rule.has("os")) return true;
        JsonObject os = rule.getAsJsonObject("os");
        return !os.has("name") || "osx".equals(os.get("name").getAsString());
    }

    private static String assetIndex(JsonObject version) {
        if (version.has("assetIndex")) {
            JsonObject assetIndex = version.getAsJsonObject("assetIndex");
            if (assetIndex.has("id")) return assetIndex.get("id").getAsString();
        }
        return version.has("assets") ? version.get("assets").getAsString() : MC_VERSION;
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

    private static Endpoint currentEndpoint() {
        Minecraft client = Minecraft.getInstance();
        ServerData data = client.getCurrentServer();
        return data == null || data.ip == null || data.ip.isBlank() ? null : Endpoint.parse(data.ip);
    }

    private record Endpoint(String host, int port) {
        static Endpoint parse(String raw) {
            String value = raw.trim();
            int colon = value.lastIndexOf(':');
            if (colon > 0 && colon < value.length() - 1) {
                try {
                    return new Endpoint(value.substring(0, colon), Integer.parseInt(value.substring(colon + 1)));
                } catch (NumberFormatException ignored) {
                    return new Endpoint(value, DEFAULT_PORT);
                }
            }
            return new Endpoint(value, DEFAULT_PORT);
        }
    }

    public record LaunchResult(boolean ok, Process process, Path logFile, String message) {
        static LaunchResult error(String message) {
            return new LaunchResult(false, null, null, message);
        }
    }
}
