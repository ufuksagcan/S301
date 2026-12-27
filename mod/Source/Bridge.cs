using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace Celeste.Mod.S301Bridge;

/// <summary>
/// Python ile satır tabanlı bağlantı. Yalnızca bu bilgisayardan gelen tek istemciyi kabul eder.
/// Oyuna bağımlı değildir.
/// </summary>
public sealed class Bridge : IDisposable {
    private readonly TcpListener listener;
    private volatile Client client;

    private sealed class Client {
        public TcpClient Tcp;
        public StreamWriter Writer;
        public readonly BlockingCollection<string> Commands = new();
    }

    public Bridge(int port) {
        listener = new TcpListener(IPAddress.Loopback, port);
        listener.Start();
        new Thread(AcceptLoop) { IsBackground = true, Name = "S301Bridge" }.Start();
    }

    public bool Connected => client != null;

    /// <summary>Sıradaki komutu bekler. Süre dolarsa ya da istemci yoksa false döner.</summary>
    public bool TryRead(out string command, int timeoutMs) {
        command = null;
        Client c = client;
        return c != null && c.Commands.TryTake(out command, timeoutMs);
    }

    public void Send(string line) {
        Client c = client;
        if (c == null) return;
        try {
            c.Writer.Write(line + "\n");
            c.Writer.Flush();
        } catch (Exception e) when (e is IOException or ObjectDisposedException) {
            c.Tcp.Close();
        }
    }

    public void Dispose() {
        listener.Stop();
        client?.Tcp.Close();
    }

    private void AcceptLoop() {
        while (true) {
            Client c = new();
            try {
                c.Tcp = listener.AcceptTcpClient();
            } catch (Exception e) when (e is SocketException or ObjectDisposedException or InvalidOperationException) {
                return;
            }
            try {
                c.Tcp.NoDelay = true;
                UTF8Encoding utf8 = new(false);
                c.Writer = new StreamWriter(c.Tcp.GetStream(), utf8);
                using StreamReader reader = new(c.Tcp.GetStream(), utf8);
                c.Writer.Write("{\"type\":\"hello\",\"protocol\":1}\n");
                c.Writer.Flush();
                client = c;
                while (reader.ReadLine() is { } line) c.Commands.Add(line);
            } catch (Exception e) when (e is IOException or ObjectDisposedException) {
                // bağlantı koptu, yeni istemci beklenir
            } finally {
                client = null;
                c.Tcp.Close();
            }
        }
    }
}
