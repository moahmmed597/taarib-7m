// تعريبات 7M — one-click Arabic localization installer and remover.
//
// One Windows exe per game (.NET Framework 4.8, present on every Windows 10/11).
// scripts/build_installer.py embeds the game's art, icon and manifest.json, then
// compiles this file with the csc.exe that ships with Windows. The localization
// files are NOT embedded: the tool reads them from the manual-install folder that
// sits next to it in the package (one copy of the files serves both ways), and
// checks each one's SHA-256 before writing. Do not edit a generated copy.
//
// A payload file with an `entry` is a file INSIDE a zip/jar container of the game
// (e.g. a font inside desktop-1.0.jar); the tool replaces that entry in place.
//
// Rules this tool enforces (CONSTITUTION_7M.md, pillar 2 items 6 and 14):
//  * originals are kept OUTSIDE the game folder: %ProgramData%\Taarib7M\<slug>\<dir-hash>\
//    with state.json recording SHA-256 before and after for every file;
//  * every written file is verified by SHA-256; nothing temporary is left in the game folder;
//  * a file the game changed after an update is never overwritten by an old localization
//    (install refuses unless --force) and never "restored" to an older original on removal;
//  * save files are never touched (only the payload paths are written).
//
// Command line (also used by the automated self-test):
//   --install | --uninstall | --status   --game <dir>  [--quiet] [--force]
//   [--backup-root <dir>] [--no-registry] [--result <file.json>]
// Exit codes: 0 ok, 1 error, 2 not a game folder, 3 game version differs,
//             4 needs administrator rights, 5 game is running, 6 nothing installed.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Taarib7M
{
    public class LinkItem { public string label { get; set; } public string url { get; set; } }

    public class PayloadFile
    {
        public string path { get; set; }
        public string sha256 { get; set; }
        public long size { get; set; }
        public List<string> original_sha256 { get; set; }
        public string src { get; set; }     // path inside the manual folder
        public string entry { get; set; }   // set: replace this entry inside the zip/jar at `path`
    }

    public class Manifest
    {
        public string game_name { get; set; }
        public string title { get; set; }
        public string slug { get; set; }
        public string version { get; set; }
        public string publisher { get; set; }
        public string marker { get; set; }
        public string steam_folder { get; set; }
        public string epic_folder { get; set; }
        public string fallback_dir { get; set; }
        public string accent { get; set; }
        public string credit { get; set; }
        public List<string> notes { get; set; }
        public List<LinkItem> links { get; set; }
        public List<PayloadFile> files { get; set; }
        public List<Variant> variants { get; set; }
        public string manual_dir { get; set; }   // folder next to the exe holding the files
        public string sample_text { get; set; }  // sentence drawn in each font choice, in the game's own Arabic font
    }

    // A font choice: extra files installed on top of the common ones (zip entries under __variants/<id>/).
    public class Variant
    {
        public string id { get; set; }
        public string label { get; set; }
        public string font { get; set; }   // resource name of the font used to draw this choice, or null
        public double scale { get; set; }  // Arabic size of this choice relative to the first (1.0 = as tested)
        public string caption { get; set; } // small line under the name (default: the size in percent)
        public List<PayloadFile> files { get; set; }
    }

    public class StateFile
    {
        public string path { get; set; }
        public bool existed { get; set; }
        public string original_sha256 { get; set; }
        public string installed_sha256 { get; set; }
    }

    public class State
    {
        public string slug { get; set; }
        public string version { get; set; }
        public string variant { get; set; }
        public string game_dir { get; set; }
        public string installed_at { get; set; }
        public List<StateFile> files { get; set; }
    }

    public class InstallerException : Exception
    {
        public int Code;
        public InstallerException(int code, string message) : base(message) { Code = code; }
    }

    public enum GameState { NoGame, NotInstalled, Installed, OtherVersion, OtherVariant, Incomplete, VersionMismatch }

    // One file to install (a whole game file, or an entry inside a game zip/jar).
    public class Item
    {
        public PayloadFile F;
        public Item(PayloadFile f) { F = f; }
        public bool IsEntry { get { return !string.IsNullOrEmpty(F.entry); } }
        public string Key { get { return (F.path + "!" + (F.entry ?? "")).ToLowerInvariant(); } }
    }

    public static class Res
    {
        public static Stream Open(string name)
        {
            return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        }

        public static byte[] Bytes(string name)
        {
            using (Stream s = Open(name))
            {
                if (s == null) return null;
                MemoryStream ms = new MemoryStream();
                s.CopyTo(ms);
                return ms.ToArray();
            }
        }

        public static Manifest LoadManifest()
        {
            string json = Encoding.UTF8.GetString(Bytes("manifest.json"));
            JavaScriptSerializer js = new JavaScriptSerializer();
            js.MaxJsonLength = int.MaxValue;
            Manifest m = js.Deserialize<Manifest>(json);
            if (m.notes == null) m.notes = new List<string>();
            if (m.links == null) m.links = new List<LinkItem>();
            if (m.files == null) m.files = new List<PayloadFile>();
            if (m.variants == null) m.variants = new List<Variant>();
            foreach (Variant v in m.variants) if (v.files == null) v.files = new List<PayloadFile>();
            return m;
        }
    }

    public class Engine
    {
        public Manifest M;
        public string BackupBase;
        public bool NoRegistry;
        public bool Force;
        public Action<int, string> Progress = delegate { };
        public List<string> Notes = new List<string>();
        public string VariantId;   // chosen font; null = the first one

        public Engine(Manifest m, string backupBase)
        {
            M = m;
            BackupBase = string.IsNullOrEmpty(backupBase)
                ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Taarib7M")
                : backupBase;
        }

        public Variant CurrentVariant()
        {
            if (M.variants.Count == 0) return null;
            foreach (Variant v in M.variants) if (v.id == VariantId) return v;
            return M.variants[0];
        }

        // Common files plus the chosen font's files (a font file replaces a common file of the same path/entry).
        public List<Item> Items()
        {
            Variant v = CurrentVariant();
            List<Item> list = new List<Item>();
            HashSet<string> over = new HashSet<string>();
            if (v != null) foreach (PayloadFile f in v.files) over.Add(new Item(f).Key);
            foreach (PayloadFile f in M.files) { Item it = new Item(f); if (!over.Contains(it.Key)) list.Add(it); }
            if (v != null) foreach (PayloadFile f in v.files) list.Add(new Item(f));
            return list;
        }

        // The files live in the manual folder next to this exe (see the package layout).
        public static string ExeDir() { return Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location); }
        public string ManualDir() { return Path.Combine(ExeDir(), M.manual_dir ?? ""); }
        public string SourcePath(PayloadFile f) { return Path.Combine(ManualDir(), SafeRel(f.src)); }
        public bool SourcesPresent() { return Directory.Exists(ManualDir()); }

        // Every source file must exist with the expected SHA-256 before anything is written.
        void VerifySources(List<Item> items)
        {
            if (!SourcesPresent())
                throw new InstallerException(7, "لم يُعثر على مجلد «" + M.manual_dir + "» بجانب الأداة.\nفك ضغط ملف الـ zip كاملاً أولاً، ثم شغّل الأداة من المجلد الذي استخرجته.");
            int k = 0;
            foreach (Item it in items)
            {
                Progress(2 + (int)(8.0 * k++ / Math.Max(1, items.Count)), "التحقق من ملفات التعريب...");
                string p = SourcePath(it.F);
                if (!File.Exists(p) || Sha(p) != it.F.sha256)
                    throw new InstallerException(7, "ملف تعريب ناقص أو تالف: " + it.F.src + "\nفك ضغط ملف الـ zip كاملاً مرة أخرى.");
            }
        }

        static string ShaBytes(Stream s)
        {
            using (SHA256 sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(s)).Replace("-", "").ToLowerInvariant();
        }

        // Hash of one entry inside a zip/jar, or null.
        static string EntrySha(ZipArchive z, string entry)
        {
            ZipArchiveEntry e = z.GetEntry(entry);
            if (e == null) return null;
            using (Stream s = e.Open()) return ShaBytes(s);
        }

        public static string Sha(string path)
        {
            using (SHA256 sha = SHA256.Create())
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite, 1 << 20))
            {
                return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToLowerInvariant();
            }
        }

        static string ShortHash(string text)
        {
            using (SHA256 sha = SHA256.Create())
            {
                byte[] h = sha.ComputeHash(Encoding.UTF8.GetBytes(text));
                return BitConverter.ToString(h, 0, 6).Replace("-", "").ToLowerInvariant();
            }
        }

        public static string Norm(string dir)
        {
            return Path.GetFullPath(dir.Trim().Trim('"')).TrimEnd('\\');
        }

        public bool IsGameDir(string dir)
        {
            try { return !string.IsNullOrEmpty(dir) && File.Exists(Path.Combine(Norm(dir), M.marker)); }
            catch { return false; }
        }

        public string RootFor(string gameDir)
        {
            return Path.Combine(BackupBase, M.slug, ShortHash(Norm(gameDir).ToLowerInvariant()));
        }

        static string SafeRel(string rel)
        {
            string r = rel.Replace('/', '\\');
            if (r.Length == 0 || Path.IsPathRooted(r) || r.Split('\\').Contains("..") || r.Contains(":"))
                throw new InstallerException(1, "مسار غير آمن داخل الحزمة: " + rel);
            return r;
        }

        // ---------- locating the game ----------
        public string FindGameDir()
        {
            string d = FindSteam();
            if (d == null) d = FindEpic();
            if (d == null && IsGameDir(Expand(M.fallback_dir))) d = Norm(Expand(M.fallback_dir));
            return d;
        }

        static string Expand(string s) { return string.IsNullOrEmpty(s) ? "" : Environment.ExpandEnvironmentVariables(s); }

        string FindSteam()
        {
            if (string.IsNullOrEmpty(M.steam_folder)) return null;
            List<string> roots = new List<string>();
            string sp = RegValue(Registry.CurrentUser, @"Software\Valve\Steam", "SteamPath")
                        ?? RegValue(Registry.LocalMachine, @"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath");
            if (sp == null) return null;
            sp = sp.Replace('/', '\\');
            roots.Add(sp);
            string vdf = Path.Combine(sp, @"steamapps\libraryfolders.vdf");
            if (File.Exists(vdf))
            {
                foreach (string line in File.ReadAllLines(vdf))
                {
                    string t = line.Trim();
                    if (!t.StartsWith("\"path\"", StringComparison.OrdinalIgnoreCase)) continue;
                    string[] parts = t.Split('"');
                    if (parts.Length >= 4) roots.Add(parts[3].Replace(@"\\", @"\"));
                }
            }
            foreach (string r in roots)
            {
                string p = Path.Combine(r, @"steamapps\common", M.steam_folder);
                if (IsGameDir(p)) return Norm(p);
            }
            return null;
        }

        string FindEpic()
        {
            if (string.IsNullOrEmpty(M.epic_folder)) return null;
            string p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Epic Games", M.epic_folder);
            if (IsGameDir(p)) return Norm(p);
            string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), @"Epic\EpicGamesLauncher\Data\Manifests");
            if (!Directory.Exists(dir)) return null;
            foreach (string item in Directory.GetFiles(dir, "*.item"))
            {
                try
                {
                    JavaScriptSerializer js = new JavaScriptSerializer();
                    Dictionary<string, object> d = js.Deserialize<Dictionary<string, object>>(File.ReadAllText(item));
                    object loc;
                    if (d.TryGetValue("InstallLocation", out loc) && loc != null)
                    {
                        string l = loc.ToString();
                        if (l.IndexOf(M.epic_folder, StringComparison.OrdinalIgnoreCase) >= 0 && IsGameDir(l)) return Norm(l);
                    }
                }
                catch { }
            }
            return null;
        }

        static string RegValue(RegistryKey hive, string key, string name)
        {
            try
            {
                using (RegistryKey k = hive.OpenSubKey(key))
                {
                    object v = k == null ? null : k.GetValue(name);
                    return v == null ? null : v.ToString();
                }
            }
            catch { return null; }
        }

        // ---------- state ----------
        public State LoadState(string gameDir)
        {
            string f = Path.Combine(RootFor(gameDir), "state.json");
            if (!File.Exists(f)) return null;
            return new JavaScriptSerializer().Deserialize<State>(File.ReadAllText(f, Encoding.UTF8));
        }

        void SaveState(string root, State s)
        {
            string tmp = Path.Combine(root, "state.json.tmp");
            File.WriteAllText(tmp, new JavaScriptSerializer().Serialize(s), new UTF8Encoding(false));
            string dst = Path.Combine(root, "state.json");
            if (File.Exists(dst)) File.Delete(dst);
            File.Move(tmp, dst);
        }

        static StateFile Entry(State s, string path)
        {
            if (s == null || s.files == null) return null;
            foreach (StateFile f in s.files)
                if (string.Equals(f.path, path, StringComparison.OrdinalIgnoreCase)) return f;
            return null;
        }

        public GameState Check(string gameDir, out string detail)
        {
            detail = "";
            if (!IsGameDir(gameDir)) { detail = "لم يُعثر على اللعبة في هذا المجلد."; return GameState.NoGame; }
            gameDir = Norm(gameDir);
            State st = LoadState(gameDir);
            Variant cv = CurrentVariant();
            bool same = st != null && st.version == M.version && st.variant == (cv == null ? null : cv.id);
            int ours = 0, mismatch = 0;
            List<Item> items = Items();
            Dictionary<string, ZipArchive> open = new Dictionary<string, ZipArchive>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (Item it in items)
                {
                    PayloadFile pf = it.F;
                    string t = Path.Combine(gameDir, SafeRel(pf.path));
                    if (it.IsEntry)
                    {
                        if (!File.Exists(t)) continue;
                        ZipArchive z;
                        if (!open.TryGetValue(t, out z))
                        {
                            try { z = new ZipArchive(File.OpenRead(t), ZipArchiveMode.Read); } catch { z = null; }
                            open[t] = z;
                        }
                        if (z != null && EntrySha(z, pf.entry) == pf.sha256) ours++;
                        continue;
                    }
                    string h = File.Exists(t) ? Sha(t) : null;
                    StateFile e = Entry(st, pf.path);
                    // A file whose entries this install patched has a hash known only from state.json.
                    if (h == pf.sha256 || (same && e != null && h == e.installed_sha256)) { ours++; continue; }
                    bool known = e != null && (h == e.installed_sha256 || h == e.original_sha256);
                    if (!known && h != null && pf.original_sha256 != null && pf.original_sha256.Count > 0 && !pf.original_sha256.Contains(h)) mismatch++;
                }
            }
            finally { foreach (ZipArchive z in open.Values) if (z != null) z.Dispose(); }
            if (ours == items.Count)
            {
                if (st == null) { detail = "ملفات التعريب موجودة (ثُبتت يدوياً)."; return GameState.Installed; }
                detail = "التعريب مثبّت — الإصدار " + st.version + (cv != null ? " — " + cv.label : "") + ".";
                return GameState.Installed;
            }
            if (st != null && cv != null && st.version == M.version && st.variant != cv.id)
            {
                string was = st.variant;
                foreach (Variant v in M.variants) if (v.id == st.variant) was = v.label;
                detail = "مثبّت بـ«" + was + "». اضغط «تغيير الخط» للتبديل إلى «" + cv.label + "».";
                return GameState.OtherVariant;
            }
            if (st != null && st.version != M.version) { detail = "مثبّت إصدار أقدم (" + st.version + "). التثبيت يحدّثه."; return GameState.OtherVersion; }
            if (mismatch > 0) { detail = "نسخة اللعبة لديك تختلف عن النسخة التي بُني عليها هذا التعريب (" + mismatch + " ملف)."; return GameState.VersionMismatch; }
            if (st != null) { detail = "التعريب غير مكتمل؛ غالباً أعاد تحديثٌ للعبة بعض ملفاتها. أعد التثبيت."; return GameState.Incomplete; }
            detail = "التعريب غير مثبّت.";
            return GameState.NotInstalled;
        }

        // ---------- checks ----------
        public void EnsureNotRunning()
        {
            string exe = Path.GetFileNameWithoutExtension(M.marker);
            if (!M.marker.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) return;
            if (Process.GetProcessesByName(exe).Length > 0)
                throw new InstallerException(5, "اللعبة تعمل الآن. أغلقها ثم أعد المحاولة.");
        }

        public static bool CanWrite(string dir)
        {
            try
            {
                string probe = Path.Combine(dir, ".taarib7m_write_test");
                File.WriteAllText(probe, "");
                File.Delete(probe);
                return true;
            }
            catch { return false; }
        }

        public static bool IsAdmin()
        {
            return new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
        }

        static void ClearReadOnly(string f)
        {
            if (File.Exists(f))
            {
                FileAttributes a = File.GetAttributes(f);
                if ((a & FileAttributes.ReadOnly) != 0) File.SetAttributes(f, a & ~FileAttributes.ReadOnly);
            }
        }

        static void CopyVerified(string src, string dst, string sha)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(dst));
            ClearReadOnly(dst);
            File.Copy(src, dst, true);
            if (Sha(dst) != sha) throw new InstallerException(1, "فشل التحقق من الملف بعد نسخه: " + dst);
        }

        // ---------- install ----------
        // Decide what to keep for one game file before anything is written (h = its current hash).
        StateFile Decide(PayloadFile pf, string h, State old, bool container, out bool backup)
        {
            StateFile e = Entry(old, pf.path);
            StateFile n = new StateFile { path = pf.path, installed_sha256 = container ? null : pf.sha256 };
            backup = false;
            if (e != null && (h == null || h == e.installed_sha256 || h == e.original_sha256 || (!container && h == pf.sha256)))
            {
                n.existed = e.existed; n.original_sha256 = e.original_sha256;   // keep the first original
                if (h != null && h == e.original_sha256 && e.existed) backup = true;
            }
            else if (h == null)
            {
                if (container) throw new InstallerException(3, "ملف اللعبة غير موجود: " + pf.path);
                n.existed = false; n.original_sha256 = null;
            }
            else if (!container && h == pf.sha256 && e == null)
            {
                n.existed = true; n.original_sha256 = null;                       // installed by hand earlier: no original to keep
                Notes.Add("وُجد الملف معرّباً مسبقاً دون نسخة أصلية: " + pf.path);
            }
            else
            {
                if (pf.original_sha256 != null && pf.original_sha256.Count > 0 && !pf.original_sha256.Contains(h) && !Force)
                    throw new InstallerException(3, "نسخة اللعبة لديك تختلف عن النسخة التي بُني عليها هذا التعريب.\n" +
                        "الملف: " + pf.path + "\nحدّث اللعبة أو انتظر إصداراً من التعريب يطابق نسختك.");
                n.existed = true; n.original_sha256 = h; backup = true;
            }
            return n;
        }

        public void Install(string gameDir)
        {
            if (!IsGameDir(gameDir)) throw new InstallerException(2, "هذا ليس مجلد اللعبة: لم يُعثر فيه على " + M.marker);
            gameDir = Norm(gameDir);
            EnsureNotRunning();
            if (!CanWrite(gameDir)) throw new InstallerException(4, "يحتاج التثبيت صلاحية المسؤول للكتابة في مجلد اللعبة.");

            string root = RootFor(gameDir);
            string originals = Path.Combine(root, "originals");
            Directory.CreateDirectory(originals);
            State old = LoadState(gameDir);
            Variant cv = CurrentVariant();
            State st = new State { slug = M.slug, version = M.version, variant = cv == null ? null : cv.id, game_dir = gameDir, files = new List<StateFile>() };
            List<Item> items = Items();
            VerifySources(items);

            // Pass 1: decide everything before writing anything.
            Progress(10, "فحص ملفات اللعبة...");
            List<Item> whole = items.Where(i => !i.IsEntry).ToList();
            List<string> containers = items.Where(i => i.IsEntry).Select(i => i.F.path).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
            List<StateFile> plan = new List<StateFile>();
            List<bool> needBackup = new List<bool>();
            foreach (Item it in whole)
            {
                string t = Path.Combine(gameDir, SafeRel(it.F.path));
                bool b;
                plan.Add(Decide(it.F, File.Exists(t) ? Sha(t) : null, old, false, out b));
                needBackup.Add(b);
            }
            Dictionary<string, StateFile> cplan = new Dictionary<string, StateFile>(StringComparer.OrdinalIgnoreCase);
            Dictionary<string, bool> cbackup = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);
            foreach (string c in containers)
            {
                string cc = c;
                if (whole.Any(i => string.Equals(i.F.path, cc, StringComparison.OrdinalIgnoreCase))) continue;  // written whole first
                string t = Path.Combine(gameDir, SafeRel(c));
                PayloadFile first = items.First(i => i.IsEntry && string.Equals(i.F.path, cc, StringComparison.OrdinalIgnoreCase)).F;
                bool b;
                cplan[c] = Decide(new PayloadFile { path = c, original_sha256 = first.original_sha256 }, File.Exists(t) ? Sha(t) : null, old, true, out b);
                cbackup[c] = b;
            }

            // Pass 2: keep originals (outside the game folder), then write verified files.
            int total = whole.Count + containers.Count, k = 0;
            for (int i = 0; i < whole.Count; i++)
            {
                PayloadFile pf = whole[i].F;
                string rel = SafeRel(pf.path);
                string t = Path.Combine(gameDir, rel);
                int pct = 12 + (int)(83.0 * k++ / Math.Max(1, total));
                if (needBackup[i]) KeepOriginal(t, Path.Combine(originals, rel), plan[i].original_sha256, pct);
                Progress(pct, "تثبيت: " + Path.GetFileName(rel));
                CopyVerified(SourcePath(pf), t, pf.sha256);
                st.files.Add(plan[i]);
                SaveMid(root, st, old);   // after each file, so a crash midway stays removable
            }
            foreach (string c in containers)
            {
                string cc = c;
                string rel = SafeRel(c);
                string t = Path.Combine(gameDir, rel);
                int pct = 12 + (int)(83.0 * k++ / Math.Max(1, total));
                StateFile sf = Entry(st, c);
                if (sf == null)
                {
                    sf = cplan[c];
                    if (cbackup[c]) KeepOriginal(t, Path.Combine(originals, rel), sf.original_sha256, pct);
                    st.files.Add(sf);
                }
                Progress(pct, "تثبيت داخل: " + Path.GetFileName(rel));
                List<PayloadFile> entries = items.Where(i => i.IsEntry && string.Equals(i.F.path, cc, StringComparison.OrdinalIgnoreCase)).Select(i => i.F).ToList();
                PatchContainer(t, entries);
                sf.installed_sha256 = Sha(t);
                SaveMid(root, st, old);
            }

            // Files from an older version or another font that this install no longer ships.
            if (old != null && old.files != null)
                foreach (StateFile e in old.files)
                    if (Entry(st, e.path) == null) { RestoreOne(gameDir, root, e); }

            st.installed_at = DateTime.Now.ToString("s");
            SaveState(root, st);
            if (!NoRegistry) Register(gameDir, root);
            Progress(100, "اكتمل التثبيت.");
        }

        void KeepOriginal(string target, string backup, string sha, int pct)
        {
            Progress(pct, "حفظ نسخة أصلية: " + Path.GetFileName(target));
            if (!File.Exists(backup) || Sha(backup) != sha) CopyVerified(target, backup, sha);
        }

        void SaveMid(string root, State st, State old)
        {
            st.installed_at = DateTime.Now.ToString("s");
            State mid = new State { slug = st.slug, version = st.version, variant = st.variant, game_dir = st.game_dir,
                                    installed_at = st.installed_at, files = new List<StateFile>(st.files) };
            if (old != null && old.files != null)
                foreach (StateFile e in old.files) if (Entry(st, e.path) == null) mid.files.Add(e);
            SaveState(root, mid);
        }

        // Replace entries inside a zip/jar in place, then read each one back and check its SHA-256.
        void PatchContainer(string container, List<PayloadFile> entries)
        {
            ClearReadOnly(container);
            using (FileStream fs = new FileStream(container, FileMode.Open, FileAccess.ReadWrite))
            using (ZipArchive z = new ZipArchive(fs, ZipArchiveMode.Update))
            {
                foreach (PayloadFile pf in entries)
                {
                    ZipArchiveEntry oldEntry = z.GetEntry(pf.entry);
                    if (oldEntry != null) oldEntry.Delete();
                    ZipArchiveEntry ne = z.CreateEntry(pf.entry, CompressionLevel.Optimal);
                    using (Stream src = File.OpenRead(SourcePath(pf)))
                    using (Stream dst = ne.Open())
                        src.CopyTo(dst);
                }
            }
            using (ZipArchive z = new ZipArchive(File.OpenRead(container), ZipArchiveMode.Read))
                foreach (PayloadFile pf in entries)
                    if (EntrySha(z, pf.entry) != pf.sha256)
                        throw new InstallerException(1, "فشل التحقق بعد الاستبدال داخل " + Path.GetFileName(container) + ": " + pf.entry);
        }

        // ---------- uninstall ----------
        public void Uninstall(string gameDir)
        {
            if (!IsGameDir(gameDir)) throw new InstallerException(2, "هذا ليس مجلد اللعبة: لم يُعثر فيه على " + M.marker);
            gameDir = Norm(gameDir);
            State st = LoadState(gameDir);
            if (st == null) throw new InstallerException(6, "لا توجد بيانات تثبيت لهذا المجلد؛ لم يُثبَّت التعريب بهذه الأداة.\nلإرجاع الملفات الأصلية استخدم «التحقق من سلامة الملفات» في Steam أو Epic.");
            EnsureNotRunning();
            if (!CanWrite(gameDir)) throw new InstallerException(4, "تحتاج الإزالة صلاحية المسؤول للكتابة في مجلد اللعبة.");
            string root = RootFor(gameDir);
            int k = 0;
            foreach (StateFile e in st.files)
            {
                Progress(5 + (int)(90.0 * k++ / Math.Max(1, st.files.Count)), "إرجاع: " + Path.GetFileName(e.path));
                RestoreOne(gameDir, root, e);
            }
            if (!NoRegistry) Unregister(gameDir);
            Progress(100, "أُزيل التعريب وأُعيدت الملفات الأصلية.");
            RemoveRoot(root);
        }

        void RestoreOne(string gameDir, string root, StateFile e)
        {
            string rel = SafeRel(e.path);
            string t = Path.Combine(gameDir, rel);
            string cur = File.Exists(t) ? Sha(t) : null;
            if (cur != null && cur != e.installed_sha256 && cur != e.original_sha256)
            {
                Notes.Add("تُرك كما هو (غيّره تحديث للعبة): " + e.path);
                return;
            }
            if (!e.existed)
            {
                if (cur != null) { ClearReadOnly(t); File.Delete(t); }
                return;
            }
            if (e.original_sha256 == null)
            {
                Notes.Add("لا توجد نسخة أصلية لهذا الملف؛ استخدم «التحقق من سلامة الملفات»: " + e.path);
                return;
            }
            if (cur == e.original_sha256) return;
            string b = Path.Combine(Path.Combine(root, "originals"), rel);
            if (!File.Exists(b) || Sha(b) != e.original_sha256)
            {
                Notes.Add("النسخة الأصلية مفقودة؛ استخدم «التحقق من سلامة الملفات»: " + e.path);
                return;
            }
            CopyVerified(b, t, e.original_sha256);
        }

        static void TryDeleteDir(string d)
        {
            try { if (Directory.Exists(d)) Directory.Delete(d, true); } catch { }
        }

        void RemoveRoot(string root)
        {
            string self = Assembly.GetExecutingAssembly().Location;
            bool runningInside = self.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase);
            if (!runningInside) { TryDeleteDir(root); CleanParents(root); return; }
            foreach (string d in Directory.GetDirectories(root)) TryDeleteDir(d);
            foreach (string f in Directory.GetFiles(root))
                if (!string.Equals(f, self, StringComparison.OrdinalIgnoreCase)) { try { File.Delete(f); } catch { } }
            ProcessStartInfo psi = new ProcessStartInfo("cmd.exe",
                "/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q \"" + root + "\" & rmdir \"" + Path.GetDirectoryName(root) + "\"");
            psi.CreateNoWindow = true; psi.UseShellExecute = false; psi.WindowStyle = ProcessWindowStyle.Hidden;
            try { Process.Start(psi); } catch { }
        }

        void CleanParents(string root)
        {
            try
            {
                string slugDir = Path.GetDirectoryName(root);
                if (Directory.Exists(slugDir) && !Directory.EnumerateFileSystemEntries(slugDir).Any()) Directory.Delete(slugDir);
            }
            catch { }
        }

        // ---------- Windows "Apps" entry ----------
        string RegKey(string gameDir) { return @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Taarib7M_" + M.slug + "_" + Path.GetFileName(RootFor(gameDir)); }

        void Register(string gameDir, string root)
        {
            try
            {
                string self = Assembly.GetExecutingAssembly().Location;
                string copy = Path.Combine(root, "uninstall_" + M.slug + ".exe");
                if (!string.Equals(self, copy, StringComparison.OrdinalIgnoreCase)) File.Copy(self, copy, true);
                using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RegKey(gameDir)))
                {
                    k.SetValue("DisplayName", M.title);
                    k.SetValue("DisplayVersion", M.version);
                    k.SetValue("Publisher", string.IsNullOrEmpty(M.publisher) ? "تعريبات 7M" : M.publisher);
                    k.SetValue("DisplayIcon", copy);
                    k.SetValue("InstallLocation", gameDir);
                    k.SetValue("UninstallString", "\"" + copy + "\" --uninstall --game \"" + gameDir + "\"");
                    k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    long bytes = Items().Sum(i => i.F.size);
                    k.SetValue("EstimatedSize", (int)Math.Min(int.MaxValue, bytes / 1024), RegistryValueKind.DWord);
                }
            }
            catch (Exception ex) { Notes.Add("تعذر تسجيل الأداة في «التطبيقات»: " + ex.Message); }
        }

        void Unregister(string gameDir)
        {
            try { Registry.CurrentUser.DeleteSubKeyTree(RegKey(gameDir), false); } catch { }
        }
    }

    // ---------------- command line ----------------
    public class Options
    {
        public string Action, Game, BackupRoot, Result, Screenshot, Variant;
        public bool Quiet, Force, NoRegistry, Elevated;

        public static Options Parse(string[] a)
        {
            Options o = new Options();
            for (int i = 0; i < a.Length; i++)
            {
                string s = a[i].ToLowerInvariant();
                if (s == "--install") o.Action = "install";
                else if (s == "--uninstall") o.Action = "uninstall";
                else if (s == "--status") o.Action = "status";
                else if (s == "--quiet") o.Quiet = true;
                else if (s == "--force") o.Force = true;
                else if (s == "--no-registry") o.NoRegistry = true;
                else if (s == "--elevated") o.Elevated = true;
                else if (s == "--game" && i + 1 < a.Length) o.Game = a[++i];
                else if (s == "--backup-root" && i + 1 < a.Length) o.BackupRoot = a[++i];
                else if (s == "--result" && i + 1 < a.Length) o.Result = a[++i];
                else if (s == "--screenshot" && i + 1 < a.Length) o.Screenshot = a[++i];
                else if (s == "--variant" && i + 1 < a.Length) o.Variant = a[++i];            }
            return o;
        }
    }

    public static class Cli
    {
        public static int Run(Manifest m, Options o)
        {
            Engine eng = new Engine(m, o.BackupRoot) { NoRegistry = o.NoRegistry, Force = o.Force };
            string game = string.IsNullOrEmpty(o.Game) ? eng.FindGameDir() : o.Game;
            int code = 0; string message = ""; string detail = ""; GameState gs = GameState.NoGame;
            try
            {
                if (!string.IsNullOrEmpty(o.Variant))
                {
                    if (!m.variants.Any(v => v.id == o.Variant)) throw new InstallerException(1, "خط غير معروف: " + o.Variant);
                    eng.VariantId = o.Variant;
                }
                else if (game != null && eng.IsGameDir(game))
                {
                    State cur = eng.LoadState(game);           // keep the installed font unless one is asked for
                    if (cur != null) eng.VariantId = cur.variant;
                }
                if (game == null) throw new InstallerException(2, "لم يُعثر على اللعبة.");
                if (o.Action == "install") eng.Install(game);
                else if (o.Action == "uninstall") eng.Uninstall(game);
                gs = eng.Check(game, out detail);
                message = "ok";
            }
            catch (InstallerException ex) { code = ex.Code; message = ex.Message; }
            catch (Exception ex) { code = 1; message = ex.ToString(); }
            if (!string.IsNullOrEmpty(o.Result))
            {
                Dictionary<string, object> r = new Dictionary<string, object>();
                r["code"] = code; r["message"] = message; r["state"] = gs.ToString(); r["detail"] = detail;
                r["game_dir"] = game; r["backup_dir"] = string.IsNullOrEmpty(game) ? null : eng.RootFor(game); r["notes"] = eng.Notes;
                r["variant"] = eng.CurrentVariant() == null ? null : eng.CurrentVariant().id;
                File.WriteAllText(o.Result, new JavaScriptSerializer().Serialize(r), new UTF8Encoding(false));
            }
            return code;
        }
    }

    // ---------------- window ----------------
    class Btn
    {
        public Rectangle R; public string Text; public bool Primary; public bool Hover; public bool Enabled = true; public Action Click; public string Tag;
    }

    public class MainForm : Form
    {
        [DllImport("user32.dll")] static extern bool ReleaseCapture();
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, int w, int l);

        Manifest M; Options O; Engine E;
        Image bg, logo; Color accent;
        PrivateFontCollection pfc = new PrivateFontCollection();
        FontFamily family;
        TextBox pathBox;
        List<Btn> buttons = new List<Btn>();
        Btn bInstall, bRemove, bManual, bBrowse, bClose, bMin, bNotes;
        List<Btn> chips = new List<Btn>();
        Dictionary<string, FontFamily> chipFonts = new Dictionary<string, FontFamily>();
        bool fontPicked;
        string status = "", detail = ""; int progress = -1; bool busy; GameState state = GameState.NoGame;
        BackgroundWorker worker;

        const int W = 1000;
        int H = 600, Y;   // Y: extra height for the font row when the game has more than one font

        public MainForm(Manifest m, Options o)
        {
            M = m; O = o;
            E = new Engine(m, o.BackupRoot) { NoRegistry = o.NoRegistry, Force = o.Force };
            Text = M.title;
            Y = M.variants.Count > 1 ? 130 : 0;
            H = 600 + Y;
            E.VariantId = o.Variant;
            fontPicked = !string.IsNullOrEmpty(o.Variant);
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(W, H);
            DoubleBuffered = true;
            BackColor = Color.FromArgb(14, 14, 18);
            try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch { }
            accent = ParseColor(M.accent, Color.FromArgb(214, 160, 60));
            byte[] b = Res.Bytes("bg.jpg"); if (b != null) bg = Image.FromStream(new MemoryStream(b));
            b = Res.Bytes("logo.png"); if (b != null) logo = Image.FromStream(new MemoryStream(b));
            LoadFont();

            pathBox = new TextBox();
            pathBox.BorderStyle = BorderStyle.None;
            pathBox.BackColor = Color.FromArgb(28, 28, 34);
            pathBox.ForeColor = Color.FromArgb(235, 235, 240);
            pathBox.Font = new Font("Segoe UI", 10.5f);
            pathBox.RightToLeft = RightToLeft.No;
            pathBox.SetBounds(W - 40 - 470 + 12, 352 + Y, 470 - 24 - 0, 24);
            pathBox.TextChanged += delegate { if (!busy) Refresh_(); };
            Controls.Add(pathBox);

            int right = W - 40;
            bBrowse = Add(new Btn { R = new Rectangle(right - 470 - 110, 342 + Y, 100, 42), Text = "استعراض", Click = Browse });
            bInstall = Add(new Btn { R = new Rectangle(right - 230, 404 + Y, 230, 54), Text = "تثبيت التعريب", Primary = true, Click = delegate { Run("install"); } });
            bRemove = Add(new Btn { R = new Rectangle(right - 230 - 14 - 180, 404 + Y, 180, 54), Text = "إزالة التعريب", Click = delegate { Run("uninstall"); } });
            bManual = Add(new Btn { R = new Rectangle(right - 230 - 14 - 180 - 14 - 150, 404 + Y, 150, 54), Text = "الملفات اليدوية", Click = Manual });

            // Font choices: one chip per font, drawn in that font.
            if (M.variants.Count > 1)
            {
                int x = right, cw = Math.Min(190, (600 - 12 * (M.variants.Count - 1)) / M.variants.Count);
                foreach (Variant v in M.variants)
                {
                    Variant vv = v;
                    x -= cw;
                    Btn c = Add(new Btn { R = new Rectangle(x, 344, cw, 96), Text = v.label, Click = delegate { PickFont(vv.id); } });
                    c.Tag = v.id;
                    chips.Add(c);
                    x -= 12;
                    byte[] fb = string.IsNullOrEmpty(v.font) ? null : Res.Bytes(v.font);
                    if (fb != null)
                    {
                        PrivateFontCollection one = new PrivateFontCollection();
                        IntPtr p = Marshal.AllocCoTaskMem(fb.Length);
                        Marshal.Copy(fb, 0, p, fb.Length);
                        one.AddMemoryFont(p, fb.Length);
                        if (one.Families.Length > 0) chipFonts[v.id] = one.Families[0];
                    }
                }
            }
            bClose = Add(new Btn { R = new Rectangle(14, 12, 36, 32), Text = "✕", Click = delegate { if (!busy) Close(); } });
            bMin = Add(new Btn { R = new Rectangle(54, 12, 36, 32), Text = "–", Click = delegate { WindowState = FormWindowState.Minimized; } });
            bNotes = Add(new Btn { R = new Rectangle(right - 150, H - 46, 150, 30), Text = "ملاحظات مهمة", Click = ShowNotes });

            MouseMove += OnMove; MouseDown += OnDown; MouseLeave += delegate { foreach (Btn x in buttons) x.Hover = false; Invalidate(); };
            Shown += delegate
            {
                string d = !string.IsNullOrEmpty(O.Game) ? O.Game : E.FindGameDir();
                pathBox.Text = d ?? "";
                if (string.IsNullOrEmpty(d)) { status = "لم يُعثر على اللعبة تلقائياً. اضغط «استعراض» واختر مجلدها."; Invalidate(); }
                if (O.Action == "install" || O.Action == "uninstall")
                {
                    string verb = O.Action == "install" ? "تثبيت التعريب" : "إزالة التعريب";
                    if (O.Elevated || MessageBox.Show(this, verb + " الآن؟", M.title, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                        MessageBoxDefaultButton.Button1, MessageBoxOptions.RtlReading | MessageBoxOptions.RightAlign) == DialogResult.Yes)
                        Run(O.Action);
                }
            };
        }

        Btn Add(Btn b) { buttons.Add(b); return b; }

        public void Preview(string dir)
        {
            pathBox.Text = dir ?? "";
            string d;
            if (!fontPicked && E.IsGameDir(dir)) { State st = E.LoadState(dir); E.VariantId = st == null ? null : st.variant; }
            state = E.Check(dir ?? "", out d);
            status = d;
            bInstall.Text = InstallLabel(state);
            if (state == GameState.NoGame) { status = "لم يُعثر على اللعبة تلقائياً. اضغط «استعراض» واختر مجلدها."; }
            progress = -1;
        }

        static string InstallLabel(GameState gs)
        {
            return gs == GameState.Installed ? "إعادة التثبيت" : gs == GameState.OtherVersion ? "تحديث التعريب"
                 : gs == GameState.OtherVariant ? "تغيير الخط" : "تثبيت التعريب";
        }

        void PickFont(string id)
        {
            if (busy) return;
            E.VariantId = id; fontPicked = true;
            Refresh_();
        }

        // Opens the manual-install folder (the same files the tool uses) with its guide.
        void Manual()
        {
            if (!E.SourcesPresent())
            {
                Fail("لم يُعثر على مجلد «" + M.manual_dir + "» بجانب الأداة. فك ضغط ملف الـ zip كاملاً أولاً.");
                return;
            }
            try { Process.Start(new ProcessStartInfo("explorer.exe", "\"" + E.ManualDir() + "\"") { UseShellExecute = true }); } catch { }
        }

        static Color ParseColor(string s, Color fallback)
        {
            try { return string.IsNullOrEmpty(s) ? fallback : ColorTranslator.FromHtml(s); } catch { return fallback; }
        }

        void LoadFont()
        {
            byte[] f = Res.Bytes("font.ttf");
            if (f != null)
            {
                IntPtr p = Marshal.AllocCoTaskMem(f.Length);
                Marshal.Copy(f, 0, p, f.Length);
                pfc.AddMemoryFont(p, f.Length);
                family = pfc.Families[0];
            }
            else family = new FontFamily("Segoe UI");
        }

        Font F(float size, bool bold)
        {
            FontStyle st = bold && family.IsStyleAvailable(FontStyle.Bold) ? FontStyle.Bold : FontStyle.Regular;
            return new Font(family, size, st, GraphicsUnit.Pixel);
        }

        // ----- state -----
        void Refresh_()
        {
            if (busy) return;
            string dir = pathBox.Text;
            BackgroundWorker w = new BackgroundWorker();
            GameState gs = GameState.NoGame; string d = "";
            w.DoWork += delegate
            {
                try
                {
                    if (!fontPicked && E.IsGameDir(dir)) { State st = E.LoadState(dir); E.VariantId = st == null ? null : st.variant; }
                    gs = E.Check(dir, out d);
                }
                catch (Exception ex) { d = ex.Message; }
            };
            w.RunWorkerCompleted += delegate
            {
                if (dir != pathBox.Text) return;
                state = gs; detail = d; status = d;
                bInstall.Text = InstallLabel(gs);
                bInstall.Enabled = gs != GameState.NoGame;
                bRemove.Enabled = gs != GameState.NoGame && E.LoadState(dir) != null;
                Invalidate();
            };
            status = "جارٍ فحص مجلد اللعبة..."; Invalidate();
            w.RunWorkerAsync();
        }

        void Browse()
        {
            if (busy) return;
            using (FolderBrowserDialog d = new FolderBrowserDialog())
            {
                d.Description = "اختر مجلد اللعبة (المجلد الذي فيه " + M.marker + ")";
                d.ShowNewFolderButton = false;
                if (d.ShowDialog(this) == DialogResult.OK) pathBox.Text = d.SelectedPath;
            }
        }

        void ShowNotes()
        {
            StringBuilder sb = new StringBuilder();
            foreach (string n in M.notes) sb.AppendLine("• " + n);
            sb.AppendLine();
            sb.AppendLine("⚠ تنبيه التحديثات: أي تحديث للعبة، أو «التحقق من سلامة الملفات» في Steam أو Epic، يعيد الملفات الإنجليزية. عندها افتح هذه الأداة واضغط «تثبيت التعريب» مرة أخرى.");
            sb.AppendLine();
            sb.AppendLine("• ملفات الحفظ لا تُمس، والنسخ الأصلية تُحفظ خارج مجلد اللعبة.");
            sb.AppendLine("• الإزالة من هذه الأداة، أو من: الإعدادات ← التطبيقات ← " + M.title + ".");
            sb.AppendLine("• «الملفات اليدوية» يفتح مجلد التثبيت اليدوي: نفس ملفات التعريب مع ملف يشرح أين تضع كل ملف، لمن يفضّل نسخها بنفسه.");
            if (M.variants.Count > 1) sb.AppendLine("• يمكنك تغيير خط التعريب داخل اللعبة في أي وقت: اختر الخط ثم اضغط «تغيير الخط».");
            MessageBox.Show(this, sb.ToString(), M.title, MessageBoxButtons.OK, MessageBoxIcon.Information,
                MessageBoxDefaultButton.Button1, MessageBoxOptions.RtlReading | MessageBoxOptions.RightAlign);
        }

        void Run(string action)
        {
            if (busy) return;
            string dir = pathBox.Text;
            if (!E.IsGameDir(dir)) { Fail("هذا ليس مجلد اللعبة: لم يُعثر فيه على " + M.marker); return; }
            dir = Engine.Norm(dir);
            if (!Engine.CanWrite(dir) && !Engine.IsAdmin())
            {
                // Restart this tool with administrator rights for the same folder and action.
                ProcessStartInfo psi = new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,
                    "--" + action + " --elevated --game \"" + dir + "\"" + (O.Force ? " --force" : ""));
                psi.Verb = "runas"; psi.UseShellExecute = true;
                try { Process.Start(psi); Close(); } catch { Fail("تحتاج هذه العملية صلاحية المسؤول."); }
                return;
            }
            busy = true; progress = 0; status = action == "install" ? "جارٍ التثبيت..." : "جارٍ الإزالة...";
            foreach (Btn x in buttons) if (x != bClose && x != bMin) x.Enabled = false;
            pathBox.Enabled = false;
            Invalidate();
            Exception error = null;
            worker = new BackgroundWorker { WorkerReportsProgress = true };
            E.Progress = delegate(int p, string s) { worker.ReportProgress(Math.Max(0, Math.Min(100, p)), s); };
            worker.ProgressChanged += delegate(object s, ProgressChangedEventArgs e) { progress = e.ProgressPercentage; status = (string)e.UserState; Invalidate(); };
            worker.DoWork += delegate { try { if (action == "install") E.Install(dir); else E.Uninstall(dir); } catch (Exception ex) { error = ex; } };
            worker.RunWorkerCompleted += delegate
            {
                busy = false; pathBox.Enabled = true; foreach (Btn x in buttons) x.Enabled = true;
                InstallerException ie = error as InstallerException;
                if (error != null)
                {
                    progress = -1;
                    if (ie != null && ie.Code == 3 && MessageBox.Show(this, ie.Message + "\n\nالتثبيت رغم ذلك قد يسبب أخطاء في اللعبة. هل تريد المتابعة؟", M.title,
                        MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2,
                        MessageBoxOptions.RtlReading | MessageBoxOptions.RightAlign) == DialogResult.Yes)
                    { E.Force = true; Run(action); return; }
                    Fail(ie != null ? ie.Message : "حدث خطأ: " + error.Message);
                }
                else
                {
                    string msg = action == "install"
                        ? "تم تثبيت التعريب. شغّل اللعبة من Steam أو Epic كالمعتاد."
                        : "تمت إزالة التعريب وإرجاع ملفات اللعبة الأصلية.";
                    if (E.Notes.Count > 0) msg += "\n\n" + string.Join("\n", E.Notes);
                    E.Notes.Clear();
                    MessageBox.Show(this, msg, M.title, MessageBoxButtons.OK, MessageBoxIcon.Information,
                        MessageBoxDefaultButton.Button1, MessageBoxOptions.RtlReading | MessageBoxOptions.RightAlign);
                    progress = -1;
                    if (action == "uninstall" && O.Elevated) { Close(); return; }
                }
                Refresh_();
            };
            worker.RunWorkerAsync();
        }

        void Fail(string msg)
        {
            status = msg; Invalidate();
            MessageBox.Show(this, msg, M.title, MessageBoxButtons.OK, MessageBoxIcon.Error,
                MessageBoxDefaultButton.Button1, MessageBoxOptions.RtlReading | MessageBoxOptions.RightAlign);
        }

        // ----- input -----
        void OnMove(object s, MouseEventArgs e)
        {
            bool changed = false;
            foreach (Btn b in buttons) { bool h = b.R.Contains(e.Location); if (h != b.Hover) { b.Hover = h; changed = true; } }
            Btn link = LinkAt(e.Location);
            Cursor = buttons.Any(b => b.Hover && b.Enabled) || link != null ? Cursors.Hand : Cursors.Default;
            if (changed) Invalidate();
        }

        List<Btn> linkHits = new List<Btn>();
        Btn LinkAt(Point p) { foreach (Btn b in linkHits) if (b.R.Contains(p)) return b; return null; }

        void OnDown(object s, MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left) return;
            foreach (Btn b in buttons) if (b.R.Contains(e.Location)) { if (b.Enabled && b.Click != null) b.Click(); return; }
            Btn l = LinkAt(e.Location);
            if (l != null) { try { Process.Start(new ProcessStartInfo(l.Text) { UseShellExecute = true }); } catch { } return; }
            ReleaseCapture(); SendMessage(Handle, 0xA1, 0x2, 0);   // drag the borderless window
        }

        // ----- drawing -----
        static GraphicsPath Round(RectangleF r, float rad)
        {
            GraphicsPath p = new GraphicsPath(); float d = rad * 2;
            p.AddArc(r.X, r.Y, d, d, 180, 90); p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90); p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure(); return p;
        }

        static StringFormat Rtl(StringAlignment h, StringAlignment v)
        {
            StringFormat f = new StringFormat(StringFormatFlags.DirectionRightToLeft);
            f.Alignment = h; f.LineAlignment = v; f.Trimming = StringTrimming.EllipsisWord;
            return f;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;

            if (bg != null)
            {
                float sc = Math.Max((float)W / bg.Width, (float)H / bg.Height);
                float w = bg.Width * sc, h = bg.Height * sc;
                g.DrawImage(bg, (W - w) / 2, (H - h) / 2, w, h);
            }
            using (LinearGradientBrush shade = new LinearGradientBrush(new Rectangle(0, 0, W, H), Color.FromArgb(70, 0, 0, 0), Color.FromArgb(235, 8, 8, 12), 0f))
            {
                ColorBlend cb = new ColorBlend(3);
                cb.Colors = new Color[] { Color.FromArgb(40, 0, 0, 0), Color.FromArgb(150, 6, 6, 10), Color.FromArgb(238, 8, 8, 12) };
                cb.Positions = new float[] { 0f, 0.38f, 1f };
                shade.InterpolationColors = cb;
                g.FillRectangle(shade, 0, 0, W, H);
            }
            using (LinearGradientBrush bottom = new LinearGradientBrush(new Rectangle(0, H - 160, W, 160), Color.FromArgb(0, 0, 0, 0), Color.FromArgb(200, 0, 0, 0), 90f))
                g.FillRectangle(bottom, 0, H - 159, W, 159);
            using (SolidBrush ab = new SolidBrush(accent)) g.FillRectangle(ab, 0, 0, W, 3);

            int right = W - 40, colW = 600;
            RectangleF col = new RectangleF(right - colW, 0, colW, H);
            Brush white = Brushes.White;
            using (SolidBrush soft = new SolidBrush(Color.FromArgb(205, 225, 225, 232)))
            using (SolidBrush faint = new SolidBrush(Color.FromArgb(150, 210, 210, 218)))
            using (SolidBrush acc = new SolidBrush(accent))
            {
                // logo or game name
                if (logo != null)
                {
                    float sc = Math.Min(380f / logo.Width, 130f / logo.Height);
                    float w = logo.Width * sc, h = logo.Height * sc;
                    g.DrawImage(logo, right - w, 40 + (130 - h) / 2, w, h);
                }
                else using (Font f = F(46, true)) g.DrawString(M.game_name, f, white, new RectangleF(col.X, 40, colW, 130), Rtl(StringAlignment.Near, StringAlignment.Center));

                using (Font f = F(40, true)) g.DrawString("التعريب العربي", f, white, new RectangleF(col.X, 186, colW, 54), Rtl(StringAlignment.Near, StringAlignment.Center));
                using (Font f = F(17, false)) g.DrawString((string.IsNullOrEmpty(M.publisher) ? "تعريبات 7M" : M.publisher) + "  •  الإصدار " + M.version, f, acc, new RectangleF(col.X, 240, colW, 28), Rtl(StringAlignment.Near, StringAlignment.Center));

                // state pill
                string pill = state == GameState.Installed ? "مثبّت" : state == GameState.NoGame ? "اللعبة غير محددة" : state == GameState.OtherVersion ? "يوجد تحديث" : state == GameState.OtherVariant ? "مثبّت بخط آخر" : state == GameState.VersionMismatch ? "نسخة مختلفة" : state == GameState.Incomplete ? "غير مكتمل" : "غير مثبّت";
                Color pc = state == GameState.Installed ? Color.FromArgb(70, 190, 120) : state == GameState.NoGame || state == GameState.VersionMismatch ? Color.FromArgb(220, 90, 80) : accent;
                using (Font f = F(14, true))
                {
                    SizeF sz = g.MeasureString(pill, f);
                    RectangleF pr = new RectangleF(right - sz.Width - 26, 282, sz.Width + 26, 28);
                    using (GraphicsPath p = Round(pr, 14)) using (SolidBrush pb = new SolidBrush(Color.FromArgb(60, pc))) g.FillPath(pb, p);
                    using (GraphicsPath p = Round(pr, 14)) using (Pen pp = new Pen(pc, 1.2f)) g.DrawPath(pp, p);
                    using (SolidBrush tb = new SolidBrush(pc)) g.DrawString(pill, f, tb, pr, Rtl(StringAlignment.Center, StringAlignment.Center));
                }

                if (chips.Count > 0)
                {
                    using (Font f = F(14, false)) g.DrawString("خط التعريب داخل اللعبة", f, soft, new RectangleF(col.X, 318, colW, 20), Rtl(StringAlignment.Near, StringAlignment.Center));
                    Variant cur = E.CurrentVariant();
                    foreach (Btn c in chips) DrawChip(g, c, cur != null && cur.id == c.Tag);
                    DrawPreview(g);
                }
                using (Font f = F(14, false)) g.DrawString("مجلد اللعبة", f, soft, new RectangleF(col.X, 318 + Y, colW, 20), Rtl(StringAlignment.Near, StringAlignment.Center));
                RectangleF box = new RectangleF(right - 470, 342 + Y, 470, 42);
                using (GraphicsPath p = Round(box, 8)) using (SolidBrush bb = new SolidBrush(Color.FromArgb(28, 28, 34))) g.FillPath(bb, p);
                using (GraphicsPath p = Round(box, 8)) using (Pen bp = new Pen(Color.FromArgb(70, 255, 255, 255))) g.DrawPath(bp, p);

                foreach (Btn b in buttons) if (b != bNotes && !chips.Contains(b)) DrawButton(g, b);

                // progress + status
                RectangleF bar = new RectangleF(right - 436, 478 + Y, 436, 8);
                if (progress >= 0)
                {
                    using (GraphicsPath p = Round(bar, 4)) using (SolidBrush tb = new SolidBrush(Color.FromArgb(50, 255, 255, 255))) g.FillPath(tb, p);
                    float pw = Math.Max(8, bar.Width * progress / 100f);
                    RectangleF fill = new RectangleF(bar.Right - pw, bar.Y, pw, bar.Height);
                    using (GraphicsPath p = Round(fill, 4)) g.FillPath(acc, p);
                }
                using (Font f = F(14.5f, false)) g.DrawString(status, f, soft, new RectangleF(right - 560, 494 + Y, 560, 44), Rtl(StringAlignment.Near, StringAlignment.Near));

                // footer
                using (Font f = F(13.5f, true))
                {
                    Color c = bNotes.Hover ? accent : Color.FromArgb(220, 225, 225, 232);
                    using (SolidBrush nb = new SolidBrush(c)) g.DrawString("ⓘ  " + bNotes.Text, f, nb, bNotes.R, Rtl(StringAlignment.Near, StringAlignment.Center));
                }
                linkHits.Clear();
                float x = 24;
                using (Font f = F(13, false))
                {
                    foreach (LinkItem l in M.links)
                    {
                        SizeF sz = g.MeasureString(l.label, f);
                        Rectangle r = new Rectangle((int)x, H - 44, (int)sz.Width + 6, 26);
                        g.DrawString(l.label, f, acc, r.X, r.Y + 3);
                        linkHits.Add(new Btn { R = r, Text = l.url });
                        x += sz.Width + 22;
                    }
                    string credit = string.IsNullOrEmpty(M.credit) ? "تعريبات 7M" : M.credit;
                    g.DrawString(credit, f, faint, new RectangleF(right - colW, H - 44, colW - 170, 26), Rtl(StringAlignment.Near, StringAlignment.Center));
                }
            }
        }

        void DrawChip(Graphics g, Btn c, bool selected)
        {
            RectangleF r = c.R;
            Color fill = selected ? Color.FromArgb(70, accent) : (c.Hover ? Color.FromArgb(50, 255, 255, 255) : Color.FromArgb(26, 255, 255, 255));
            Color border = selected ? accent : Color.FromArgb(90, 255, 255, 255);
            using (GraphicsPath p = Round(r, 10))
            {
                using (SolidBrush fb = new SolidBrush(fill)) g.FillPath(fb, p);
                using (Pen pen = new Pen(border, selected ? 2f : 1.2f)) g.DrawPath(pen, p);
            }
            // The chip shows only the choice's name and relative size; the sample is drawn in the preview panel at the top left.
            Variant v0 = M.variants.FirstOrDefault(x => x.id == c.Tag);
            double sc0 = v0 == null || v0.scale <= 0 ? 1.0 : v0.scale;
            bool narrow = M.variants.Count > 3;
            using (Font lf = F(narrow ? 14 : 16, true))
            using (SolidBrush tb = new SolidBrush(selected ? Color.White : Color.FromArgb(215, 255, 255, 255)))
            {
                StringFormat lfmt = Rtl(StringAlignment.Center, StringAlignment.Near);
                g.DrawString((selected ? "✓ " : "") + c.Text, lf, tb, new RectangleF(r.X + 4, r.Y + 8, r.Width - 8, 50), lfmt);
            }
            string cap = v0 != null && !string.IsNullOrEmpty(v0.caption) ? v0.caption : "حجم " + Math.Round(sc0 * 100) + "%";
            using (Font sf = F(13, false))
            using (SolidBrush sb = new SolidBrush(Color.FromArgb(selected ? 230 : 160, 245, 240, 230)))
                g.DrawString(cap, sf, sb, new RectangleF(r.X + 4, r.Bottom - 28, r.Width - 8, 22), Rtl(StringAlignment.Center, StringAlignment.Center));
        }

        // Large sample of the hovered (else selected) font choice, in the game's own Arabic font, at the window's top left.
        void DrawPreview(Graphics g)
        {
            Btn hot = chips.FirstOrDefault(c => c.Hover);
            Variant cur = E.CurrentVariant();
            string id = hot != null ? hot.Tag : (cur != null ? cur.id : (chips.Count > 0 ? chips[0].Tag : null));
            if (id == null) return;
            Variant v = M.variants.FirstOrDefault(x => x.id == id);
            double sc = v == null || v.scale <= 0 ? 1.0 : v.scale;
            string sample = string.IsNullOrEmpty(M.sample_text) ? "هذا مثال لشكل التعريب" : M.sample_text;
            RectangleF r = new RectangleF(24, 64, 340, 190);
            using (GraphicsPath p = Round(r, 12)) using (SolidBrush bb = new SolidBrush(Color.FromArgb(150, 12, 12, 16))) g.FillPath(bb, p);
            using (GraphicsPath p = Round(r, 12)) using (Pen bp = new Pen(Color.FromArgb(90, 255, 255, 255), 1.2f)) g.DrawPath(bp, p);
            using (Font lf = F(14, false)) using (SolidBrush lb = new SolidBrush(Color.FromArgb(190, 255, 255, 255)))
                g.DrawString("مثال للخط", lf, lb, new RectangleF(r.X + 10, r.Y + 8, r.Width - 20, 22), Rtl(StringAlignment.Near, StringAlignment.Center));
            FontFamily ff;
            Font sf = chipFonts.TryGetValue(id, out ff) ? new Font(ff, (float)(26 * sc), FontStyle.Regular, GraphicsUnit.Pixel) : F((float)(22 * sc), false);
            using (sf) using (SolidBrush sb = new SolidBrush(Color.FromArgb(255, 245, 240, 230)))
            {
                StringFormat f2 = Rtl(StringAlignment.Center, StringAlignment.Center);
                f2.Trimming = StringTrimming.None;
                g.DrawString(sample, sf, sb, new RectangleF(r.X + 12, r.Y + 34, r.Width - 24, r.Height - 44), f2);
            }
        }

        void DrawButton(Graphics g, Btn b)
        {
            bool chrome = b == bClose || b == bMin;
            RectangleF r = b.R;
            float rad = chrome ? 6 : 10;
            Color fill, text, border;
            if (chrome)
            {
                fill = b.Hover ? (b == bClose ? Color.FromArgb(200, 200, 50, 50) : Color.FromArgb(70, 255, 255, 255)) : Color.FromArgb(0, 0, 0, 0);
                text = Color.White; border = Color.Transparent;
            }
            else if (b.Primary)
            {
                fill = b.Enabled ? (b.Hover ? ControlPaint.Light(accent, 0.25f) : accent) : Color.FromArgb(90, accent);
                text = Brightness(accent) > 0.6 ? Color.FromArgb(20, 20, 24) : Color.White; border = Color.Transparent;
            }
            else
            {
                fill = b.Hover && b.Enabled ? Color.FromArgb(55, 255, 255, 255) : Color.FromArgb(30, 255, 255, 255);
                text = b.Enabled ? Color.White : Color.FromArgb(110, 255, 255, 255);
                border = Color.FromArgb(b.Enabled ? 110 : 50, 255, 255, 255);
            }
            using (GraphicsPath p = Round(r, rad))
            {
                using (SolidBrush fb = new SolidBrush(fill)) g.FillPath(fb, p);
                if (border != Color.Transparent) using (Pen pen = new Pen(border, 1.2f)) g.DrawPath(pen, p);
            }
            using (Font f = chrome ? new Font("Segoe UI", 13f, FontStyle.Regular, GraphicsUnit.Pixel) : F(b.Primary ? 19 : 17, true))
            using (SolidBrush tb = new SolidBrush(text))
                g.DrawString(b.Text, f, tb, r, Rtl(StringAlignment.Center, StringAlignment.Center));
        }

        static double Brightness(Color c) { return (0.299 * c.R + 0.587 * c.G + 0.114 * c.B) / 255.0; }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            Manifest m = Res.LoadManifest();
            Options o = Options.Parse(args);
            if (o.Quiet || o.Action == "status") return Cli.Run(m, o);
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (!string.IsNullOrEmpty(o.Screenshot))
            {
                // Render the window off-screen to a PNG (used by the build script; no window is shown).
                using (MainForm f = new MainForm(m, o))
                using (Bitmap bmp = new Bitmap(f.ClientSize.Width, f.ClientSize.Height))
                {
                    f.Preview(o.Game);
                    f.DrawToBitmap(bmp, new Rectangle(Point.Empty, f.ClientSize));
                    bmp.Save(o.Screenshot, System.Drawing.Imaging.ImageFormat.Png);
                }
                return 0;
            }
            Application.Run(new MainForm(m, o));
            return 0;
        }
    }
}
