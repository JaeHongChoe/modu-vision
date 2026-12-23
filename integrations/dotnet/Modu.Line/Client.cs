using System.Net.Http.Headers;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Modu.Line;

public sealed record Decision(string Verdict, string[] Reasons, JsonElement[] Regions, string? DecisionId)
{
    internal static Decision Review(string reason) => new("재검", [reason], [], null);
}

public sealed class Client : IDisposable
{
    readonly HttpClient http;
    readonly Uri url;
    readonly int retries;
    readonly X509Certificate2? ca;

    public Client(Uri url, string key, string? certificate = null, double timeout = 8, int retries = 1)
    {
        if (url.Scheme is not ("http" or "https") || string.IsNullOrWhiteSpace(key) ||
            timeout is <= 0 or > 120 || retries is < 0 or > 5)
            throw new ArgumentException("Invalid line configuration");
        this.url = url;
        this.retries = retries;
        var handler = new SocketsHttpHandler { AllowAutoRedirect = false };
        if (certificate != null)
        {
            ca = X509Certificate2.CreateFromPem(File.ReadAllText(certificate, System.Text.Encoding.UTF8));
            var policy = new X509ChainPolicy { TrustMode = X509ChainTrustMode.CustomRootTrust };
            policy.CustomTrustStore.Add(ca);
            handler.SslOptions.CertificateChainPolicy = policy;
        }
        http = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(timeout), MaxResponseContentBufferSize = 16 * 1024 * 1024 };
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", key);
    }

    public async Task<Decision> InspectFileAsync(string path, string? requestId = null)
    {
        try { return await InspectBytesAsync(await File.ReadAllBytesAsync(path), Path.GetFileName(path), requestId); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        { return Decision.Review("image_unavailable"); }
    }

    public async Task<Decision> InspectBytesAsync(byte[] data, string name = "image.jpg", string? requestId = null)
    {
        if (name.Any(c => char.IsControl(c) || c is '"' or '/' or '\\'))
            return Decision.Review("invalid_filename");
        requestId ??= Guid.NewGuid().ToString("N");
        var digest = Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();
        for (int i = 0; i <= retries; i++)
        {
            try
            {
                using var request = new HttpRequestMessage(HttpMethod.Post, url);
                request.Headers.Add("Idempotency-Key", requestId);
                var form = new MultipartFormDataContent();
                request.Content = form;
                form.Add(new ByteArrayContent(data), "file", name);
                using var response = await http.SendAsync(request);
                if ((int)response.StatusCode == 200)
                {
                    using var doc = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync());
                    var root = doc.RootElement;
                    var result = root.Deserialize<Decision>(new JsonSerializerOptions(JsonSerializerDefaults.Web));
                    if (result?.Verdict is ("합격" or "불합격" or "재검") &&
                        Regex.IsMatch(result.DecisionId ?? "", "^[0-9a-f]{32}$") &&
                        result.Reasons != null && result.Reasons.All(x => x != null) &&
                        result.Regions != null && result.Regions.All(x => x.ValueKind == JsonValueKind.Object) &&
                        root.GetProperty("photoHash").GetString() == digest)
                        return result;
                    return Decision.Review("invalid_response");
                }
                if ((int)response.StatusCode is not (429 or 502 or 503 or 504))
                    return Decision.Review($"http_{(int)response.StatusCode}");
            }
            catch (Exception ex) when (ex is HttpRequestException or OperationCanceledException) { }
            catch (Exception ex) when (ex is JsonException or KeyNotFoundException or InvalidOperationException or FormatException)
            { return Decision.Review("invalid_response"); }
            if (i < retries) await Task.Delay(100 * (i + 1));
        }
        return Decision.Review("server_unavailable");
    }

    public void Dispose() { http.Dispose(); ca?.Dispose(); }
}
