package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.chat.Component;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class SocraticManager {
    private static SocraticManager instance;

    private boolean enabled = false;
    private long lastSendTime = 0;
    private static final long COOLDOWN_MS = 3000;

    private static final String[] DEATH_KEYWORDS = {
        // === Direct PvP kills (victim was X by killer) ===
        " was slain by ",
        " was shot by ",
        " was killed by ",
        " was blown up by ",
        " was fireballed by ",
        " was pummeled by ",
        " was impaled by ",
        " was destroyed by ",
        " was frozen to death by ",
        " was stung to death by ",
        " was stung to death",
        " was squashed by ",
        " was obliterated by a sonically-charged shriek",
        " was doomed to fall by ",
        " was doomed to fall",
        " was roasted in dragon's breath by ",
        " was roasted in dragon's breath",
        " was shot by a skull from ",
        " was knocked into ",
        " didn't want to live in the same world as ",
        " died because of ",
        " was killed while trying to hurt ",
        " was killed by while trying to hurt ",
        " was killed trying to hurt ",
        " was killed by [Intentional Game Design]",
        " was killed by magic",
        " was killed by even more magic",
        " was killed by using magic",

        // === Environmental deaths with "escape/fighting" suffix ===
        " walked into a cactus while trying to escape ",
        " walked into a cactus whilst trying to escape ",
        " drowned while trying to escape ",
        " drowned whilst trying to escape ",
        " was burned to a crisp while fighting ",
        " was burned to a crisp whilst fighting ",
        " was burnt to a crisp while fighting ",
        " was burnt to a crisp whilst fighting ",
        " burned to death while fighting ",
        " burned to death whilst fighting ",
        " hit the ground too hard while trying to escape ",
        " hit the ground too hard whilst trying to escape ",
        " experienced kinetic energy while trying to escape ",
        " experienced kinetic energy whilst trying to escape ",
        " tried to swim in lava to escape ",
        " suffocated in a wall while fighting ",
        " suffocated in a wall whilst fighting ",
        " was struck by lightning while fighting ",
        " was struck by lightning whilst fighting ",
        " starved to death while fighting ",
        " starved to death whilst fighting ",
        " withered away while fighting ",
        " withered away whilst fighting ",
        " was impaled on a stalagmite while fighting ",
        " was impaled on a stalagmite whilst fighting ",
        " walked into fire while fighting ",
        " walked into fire whilst fighting ",
        " was poked to death by a sweet berry bush while trying to escape ",
        " was poked to death by a sweet berry bush whilst trying to escape ",
        " left the confines of this world while fighting ",
        " left the confines of this world whilst fighting ",
        " died from dehydration while trying to escape ",
        " died from dehydration whilst trying to escape ",
        " walked into the danger zone due to ",
        " walked into danger zone due to ",
        " went off with a bang while fighting ",
        " went off with a bang whilst fighting ",
        " went off with a bang due to ",
        " was squashed by a falling anvil while fighting ",
        " was squashed by a falling block while fighting ",
        " was skewered by a falling stalactite while fighting ",
        " was killed while fighting ",
        " was killed whilst fighting ",

        // === Environmental deaths (no killer, but findKiller gates safely) ===
        " was pricked to death",
        " drowned",
        " died from dehydration",
        " experienced kinetic energy",
        " blew up",
        " hit the ground too hard",
        " fell from a high place",
        " fell off a ladder",
        " fell off some vines",
        " fell off some weeping vines",
        " fell off some twisting vines",
        " fell off scaffolding",
        " fell while climbing",
        " fell out of the world",
        " was impaled on a stalagmite",
        " was squashed by a falling anvil",
        " was squashed by a falling block",
        " was skewered by a falling stalactite",
        " went up in flames",
        " burned to death",
        " went off with a bang",
        " tried to swim in lava",
        " was struck by lightning",
        " discovered the floor was lava",
        " was killed by magic",
        " froze to death",
        " was poked to death by a sweet berry bush",
        " starved to death",
        " suffocated in a wall",
        " was squished too much",
        " left the confines of this world",
        " withered away",
        " died",
        " was killed",
        " fell too far and was finished by ",

        // === 2b2t custom death messages ===
        " was violently assassinated by ",
        " was stabbed by ",
        " was murdered by ",
        " was eliminated by ",
        " was terminated by ",
        " was executed by ",
        " was finished off by ",
        " was wrecked by ",

        // === Chinese server messages ===
        "被", "击杀", "杀死",
    };

    private static final Pattern COLOR_CODE = Pattern.compile("§[0-9a-fk-or]");
    private static final Pattern BRACKET_ITEM = Pattern.compile("\\[([^\\[\\]]+)]");
    private static final Pattern AFTER_KILLER_WEAPON = Pattern.compile(
        "\\s+(?:with|using)\\s+(?:a |an )?(.+?)$", Pattern.CASE_INSENSITIVE);
    private static final Pattern BY_PLAYER = Pattern.compile(
        "(?:by|escape|fighting|hurt|due to|world as|finished by)\\s+([A-Za-z0-9_]{3,16})");

    private SocraticManager() {}

    public static SocraticManager getInstance() {
        if (instance == null) instance = new SocraticManager();
        return instance;
    }

    public void onSystemMessage(Component component) {
        if (!enabled) return;
        Minecraft mc = Minecraft.getInstance();
        LocalPlayer player = mc.player;
        if (player == null || mc.getConnection() == null) return;

        long now = System.currentTimeMillis();
        if (now - lastSendTime < COOLDOWN_MS) return;

        String raw = component.getString();
        if (raw == null || raw.isEmpty()) return;

        String text = COLOR_CODE.matcher(raw).replaceAll("");
        text = text.trim();

        if (!looksLikeDeathMessage(text)) return;

        String selfName = player.getGameProfile().name();

        List<String> onlineNames = new ArrayList<>();
        for (PlayerInfo info : mc.getConnection().getListedOnlinePlayers()) {
            String name = info.getProfile().name();
            if (name != null && !name.equals(selfName)) {
                onlineNames.add(name);
            }
        }
        onlineNames.sort(Comparator.comparingInt(String::length).reversed());

        String killer = findKiller(text, selfName, onlineNames);
        if (killer == null) return;

        String weapon = extractWeapon(text, killer);

        String msg;
        if (weapon != null) {
            String isAre = weapon.endsWith("s") ? "are" : "is";
            msg = String.format("> %s if the %s %s your power, what are u without them?",
                killer, weapon, isAre);
        } else {
            msg = String.format("> %s if brute force is your power, what are u without it?",
                killer);
        }

        player.connection.sendChat(msg);
        lastSendTime = now;
    }

    private boolean looksLikeDeathMessage(String text) {
        String lower = text.toLowerCase();
        for (String kw : DEATH_KEYWORDS) {
            if (lower.contains(kw.toLowerCase())) return true;
        }
        return false;
    }

    private String findKiller(String text, String selfName, List<String> onlineNames) {
        for (String name : onlineNames) {
            int idx = text.lastIndexOf(name);
            if (idx <= 0) continue;
            char before = text.charAt(idx - 1);
            if (before != ' ' && before != ']') continue;
            int end = idx + name.length();
            if (end < text.length()) {
                char after = text.charAt(end);
                if (Character.isLetterOrDigit(after) || after == '_') continue;
            }
            if (text.startsWith(name)) continue;
            return name;
        }

        Matcher m = BY_PLAYER.matcher(text);
        String lastMatch = null;
        while (m.find()) {
            String candidate = m.group(1);
            if (!candidate.equals(selfName)) lastMatch = candidate;
        }
        return lastMatch;
    }

    private String extractWeapon(String text, String killer) {
        Matcher m = BRACKET_ITEM.matcher(text);
        String weapon = null;
        while (m.find()) weapon = m.group(1);
        if (weapon != null) return weapon;

        int killerIdx = text.lastIndexOf(killer);
        if (killerIdx >= 0) {
            String afterKiller = text.substring(killerIdx + killer.length());
            Matcher wm = AFTER_KILLER_WEAPON.matcher(afterKiller);
            if (wm.find()) {
                String w = wm.group(1).trim();
                if (!w.isEmpty() && w.length() < 60) return w;
            }
        }

        return null;
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() { enabled = !enabled; }

    public void setEnabled(boolean e) {
        if (this.enabled == e) return;
        this.enabled = e;
    }

    public String getFormattedStatus() {
        return enabled ? "§a开" : "§c关";
    }
}
