using Modu.Line;
using var client = new Client(new Uri("http://127.0.0.1:1/infer"), "test", timeout: .2);
foreach (var decision in new[] {
    await client.InspectFileAsync(Guid.NewGuid().ToString()),
    await client.InspectBytesAsync([1,2,3]),
    await client.InspectBytesAsync([], "bad\rname")
})
    if (decision.Verdict != "재검" || decision.DecisionId != null) throw new Exception("Unsafe failure");

// Serve a transient admission failure followed by the original decision.
var listener = new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0);
listener.Start();
var port = ((System.Net.IPEndPoint)listener.LocalEndpoint).Port;
var keys = new List<string>();
byte[] photo = [4, 5, 6];
var digest = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(photo)).ToLowerInvariant();
var id = new string('a', 32);
var fixture = Task.Run(async () =>
{
    foreach (var status in new[] { "503 Busy", "200 OK", "200 OK" })
    {
        using var conn = await listener.AcceptTcpClientAsync();
        using var stream = conn.GetStream();
        var header = new List<byte>();
        while (header.Count < 16384)
        {
            int b = stream.ReadByte();
            if (b < 0) throw new EndOfStreamException();
            header.Add((byte)b);
            if (header.Count >= 4 && header.TakeLast(4).SequenceEqual(new byte[] {13,10,13,10})) break;
        }
        var lines = System.Text.Encoding.ASCII.GetString(header.ToArray()).Split("\r\n");
        string Value(string name) => lines.Single(s => s.StartsWith(name + ":", StringComparison.OrdinalIgnoreCase)).Split(':',2)[1].Trim();
        keys.Add(Value("Idempotency-Key"));
        var payload = new byte[int.Parse(Value("Content-Length"))];
        await stream.ReadExactlyAsync(payload);
        var body = System.Text.Json.JsonSerializer.Serialize(new {
            verdict="합격", reasons=new[] { "OK" }, regions=Array.Empty<object>(), decisionId=id,
            photoHash=keys.Count == 3 ? "invalid" : digest
        });
        var bytes = System.Text.Encoding.UTF8.GetBytes(body);
        await stream.WriteAsync(System.Text.Encoding.ASCII.GetBytes($"HTTP/1.1 {status}\r\nContent-Length: {bytes.Length}\r\nConnection: close\r\n\r\n"));
        await stream.WriteAsync(bytes);
    }
});
try
{
    using var connected = new Client(new Uri($"http://127.0.0.1:{port}/infer"), "token");
    var folder = Directory.CreateTempSubdirectory("라인 시험 ");
    Decision result;
    try
    {
        var path = Path.Combine(folder.FullName, "부품 사진.jpg");
        await File.WriteAllBytesAsync(path, photo);
        result = await connected.InspectFileAsync(path);
    }
    finally { folder.Delete(recursive: true); }
    if (result.Verdict != "합격" || result.DecisionId != id) throw new Exception("Decision lost");
    if ((await connected.InspectBytesAsync(photo)).Verdict != "재검") throw new Exception("Wrong photo accepted");
    await fixture.WaitAsync(TimeSpan.FromSeconds(10));
    if (keys.Count != 3 || keys[0] != keys[1] || keys[1] == keys[2]) throw new Exception("Wrong replay key");
}
finally { listener.Stop(); }
