package com.mcclient;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

public final class FabricBotcBridgeServer {
    private static final int DEFAULT_PORT = 8765;
    private static final FabricBotcBridgeServer INSTANCE = new FabricBotcBridgeServer();

    private final List<Socket> clients = new CopyOnWriteArrayList<>();
    private volatile boolean started = false;
    private ServerSocket serverSocket;

    private FabricBotcBridgeServer() {
    }

    public static FabricBotcBridgeServer getInstance() {
        return INSTANCE;
    }

    public synchronized void start() {
        if (started) {
            return;
        }
        started = true;
        Thread thread = new Thread(this::runServer, "mcclient-botc-bridge");
        thread.setDaemon(true);
        thread.start();
    }

    public int connectedClients() {
        cleanupClients();
        return clients.size();
    }

    public boolean sendCommand(String sender, String command, CommandAimTarget aim) {
        cleanupClients();
        if (clients.isEmpty()) {
            return false;
        }
        String payload = commandPayload(sender, command, aim) + "\n";
        boolean sent = false;
        for (Socket client : clients) {
            try {
                BufferedWriter writer = new BufferedWriter(new OutputStreamWriter(client.getOutputStream(), StandardCharsets.UTF_8));
                writer.write(payload);
                writer.flush();
                sent = true;
            } catch (IOException ignored) {
                closeClient(client);
            }
        }
        return sent;
    }

    private void runServer() {
        try (ServerSocket server = new ServerSocket(DEFAULT_PORT, 8, InetAddress.getByName("127.0.0.1"))) {
            this.serverSocket = server;
            Mcclient.LOGGER.info("BotC Fabric bridge listening on 127.0.0.1:{}", DEFAULT_PORT);
            while (started) {
                Socket client = server.accept();
                clients.add(client);
                Mcclient.LOGGER.info("BotC Fabric bridge client connected: {}", client.getRemoteSocketAddress());
            }
        } catch (IOException exc) {
            Mcclient.LOGGER.warn("BotC Fabric bridge stopped: {}", exc.toString());
        } finally {
            started = false;
            for (Socket client : clients) {
                closeClient(client);
            }
            clients.clear();
        }
    }

    private void cleanupClients() {
        for (Socket client : clients) {
            if (client.isClosed() || !client.isConnected()) {
                closeClient(client);
            }
        }
    }

    private void closeClient(Socket client) {
        clients.remove(client);
        try {
            client.close();
        } catch (IOException ignored) {
        }
    }

    private static String commandPayload(String sender, String command, CommandAimTarget aim) {
        return "{"
            + "\"type\":\"command\","
            + "\"sender\":\"" + escape(sender) + "\","
            + "\"command\":\"" + escape(command) + "\","
            + "\"aim\":{"
            + "\"x\":" + aim.x() + ","
            + "\"y\":" + aim.y() + ","
            + "\"z\":" + aim.z() + ","
            + "\"blockX\":" + aim.blockX() + ","
            + "\"blockY\":" + aim.blockY() + ","
            + "\"blockZ\":" + aim.blockZ() + ","
            + "\"face\":" + aim.face() + ","
            + "\"entityId\":" + aim.entityId()
            + "}}";
    }

    private static String escape(String value) {
        return value
            .replace("\\", "\\\\")
            .replace("\"", "\\\"")
            .replace("\n", "\\n")
            .replace("\r", "\\r");
    }
}
