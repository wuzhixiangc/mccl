package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.client.player.LocalPlayer;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

public class PlayerFinderManager {
    private static PlayerFinderManager instance;

    private boolean enabled = false;
    private final List<PlayerInfo> players = new ArrayList<>();
    private int scanCounter = 0;
    private static final int SCAN_INTERVAL = 10;

    public record PlayerInfo(String name, double distance, double x, double y, double z) {}

    private PlayerFinderManager() {}

    public static PlayerFinderManager getInstance() {
        if (instance == null) instance = new PlayerFinderManager();
        return instance;
    }

    public void tick() {
        if (!enabled) return;
        scanCounter++;
        if (scanCounter < SCAN_INTERVAL) return;
        scanCounter = 0;

        players.clear();
        Minecraft mc = Minecraft.getInstance();
        LocalPlayer self = mc.player;
        ClientLevel level = mc.level;
        if (self == null || level == null) return;

        double px = self.getX(), py = self.getY(), pz = self.getZ();

        for (AbstractClientPlayer p : level.players()) {
            if (p == self) continue;
            double dx = p.getX() - px;
            double dy = p.getY() - py;
            double dz = p.getZ() - pz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            String name = p.getGameProfile().name();
            players.add(new PlayerInfo(name, dist, p.getX(), p.getY(), p.getZ()));
        }

        players.sort(Comparator.comparingDouble(PlayerInfo::distance));
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() { enabled = !enabled; if (!enabled) players.clear(); }

    public void setEnabled(boolean e) {
        if (this.enabled == e) return;
        this.enabled = e;
        if (!e) players.clear();
    }

    public List<PlayerInfo> getPlayers() { return players; }

    public int getPlayerCount() { return players.size(); }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";
        if (players.isEmpty()) return "§a0人";
        return String.format("§a%d人 §e近:%s §7%.0fm",
            players.size(),
            players.get(0).name(),
            players.get(0).distance());
    }

    public List<String> getDetailLines() {
        List<String> lines = new ArrayList<>();
        for (PlayerInfo p : players) {
            lines.add(String.format("  §e%s §7%.0fm (%.0f,%.0f,%.0f)",
                p.name(), p.distance(), p.x(), p.y(), p.z()));
        }
        return lines;
    }
}
