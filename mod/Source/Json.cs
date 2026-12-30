using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Celeste.Mod.S301Bridge;

/// <summary>
/// Küçük JSON yazıcısı. Sayıları her zaman noktayla yazar: Türkçe Windows'ta varsayılan
/// biçim ondalık virgül kullanır ve JSON'u bozar.
/// </summary>
public sealed class Json {
    private readonly StringBuilder text = new("{");

    public static string Number(double v) => v.ToString("0.####", CultureInfo.InvariantCulture);

    public static string Quote(string s) {
        StringBuilder q = new("\"");
        foreach (char ch in s) {
            if (ch is '"' or '\\') q.Append('\\').Append(ch);
            else if (ch < ' ') q.Append("\\u").Append(((int) ch).ToString("x4"));
            else q.Append(ch);
        }
        return q.Append('"').ToString();
    }

    public static string List(IEnumerable<string> items) => "[" + string.Join(",", items) + "]";

    public Json Raw(string key, string value) {
        if (text.Length > 1) text.Append(',');
        text.Append(Quote(key)).Append(':').Append(value);
        return this;
    }

    public Json Add(string key, string value) => Raw(key, Quote(value));
    public Json Add(string key, double value) => Raw(key, Number(value));
    public Json Add(string key, bool value) => Raw(key, value ? "true" : "false");

    public override string ToString() => text + "}";
}
