package com.syndict.kewen;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Button;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;

/**
 * 設置頁“軟件更新”：從薪典網站下載最新客文輸入法 APK，交給系統安裝（覆蓋安裝，數據、設置都留着）。
 *
 * 網站 /shuru/app.json（scripts/deploy-shuru.sh 生成）：{version, build, file, size, sha256}。
 * 本機版本＝APK 資產 meihui_app_version.txt（repack.sh 打包時寫，“版本名 打包時間”，如 0.5 20261220-1530）。
 * 版本名（rime-android/VERSION）給人看；比新舊只看打包時間，網站的不比它新就“已是最新版”。
 * 下載到 App 私有快取，校驗 SHA-256 後用 PackageInstaller 安裝；Android 8 起要先允許“安裝未知應用”，沒允許就帶去設置頁，回來自動接着裝。
 * 簽名不同（別處下載的同名包）系統會拒絕，提示到網站重裝。
 */
public final class AppUpdate extends Activity {
    static final String BASE = "https://www.syndict.com/shuru/";
    static final String VERSION_ASSET = "meihui_app_version.txt";
    static final String ACTION_STATUS = "com.syndict.kewen.APP_UPDATE_STATUS";
    static final Pattern FILE = Pattern.compile("kewen-meihui[a-z0-9_.\\-]*\\.apk");
    static final long MAX_FILE = 300L << 20;
    static final AtomicBoolean BUSY = new AtomicBoolean();

    private final Handler ui = new Handler(Looper.getMainLooper());
    private AlertDialog dlg;
    private volatile JSONObject remote;
    private File apk;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        dlg = new AlertDialog.Builder(this, AlertDialog.THEME_DEVICE_DEFAULT_LIGHT)
                .setTitle("軟件更新")
                .setMessage("正在連接薪典網站…")
                .setNegativeButton("關閉", null)
                .setPositiveButton(" ", null)
                .create();
        dlg.setCanceledOnTouchOutside(false);
        dlg.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override public void onDismiss(DialogInterface d) { finish(); }
        });
        dlg.show();
        dlg.getButton(DialogInterface.BUTTON_POSITIVE).setVisibility(android.view.View.GONE);
        if (ACTION_STATUS.equals(getIntent().getAction())) {
            onStatus(getIntent());
            return;
        }
        if (BUSY.get()) {
            say("上一次更新還在進行，稍候再點一次看看。", null, null);
            return;
        }
        check();
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (ACTION_STATUS.equals(i.getAction())) onStatus(i);
    }

    @Override
    protected void onDestroy() {
        if (dlg != null && dlg.isShowing()) {
            dlg.setOnDismissListener(null);
            dlg.dismiss();
        }
        super.onDestroy();
    }

    // ── 界面（同 DictUpdate）──

    private void say(final String msg, final String positive, final Runnable action) {
        ui.post(new Runnable() {
            @Override public void run() {
                if (isFinishing() || dlg == null) return;
                dlg.setMessage(msg);
                Button ok = dlg.getButton(DialogInterface.BUTTON_POSITIVE);
                Button no = dlg.getButton(DialogInterface.BUTTON_NEGATIVE);
                no.setText(positive == null ? "關閉" : "以後再說");
                if (positive == null) {
                    ok.setVisibility(android.view.View.GONE);
                } else {
                    ok.setVisibility(android.view.View.VISIBLE);
                    ok.setText(positive);
                    ok.setOnClickListener(new android.view.View.OnClickListener() {
                        @Override public void onClick(android.view.View v) { action.run(); }
                    });
                }
            }
        });
    }

    private void busy(final String msg) {
        ui.post(new Runnable() {
            @Override public void run() {
                if (isFinishing() || dlg == null) return;
                dlg.setMessage(msg);
                dlg.getButton(DialogInterface.BUTTON_POSITIVE).setVisibility(android.view.View.GONE);
                dlg.getButton(DialogInterface.BUTTON_NEGATIVE).setText("關閉");
            }
        });
    }

    /** "0.5 20261220-1530" → 打包時間 20261220-1530（沒有版本名的也照取最後一段）。 */
    static String build(String v) {
        if (v == null) return null;
        String[] t = v.trim().split("\\s+");
        return t[t.length - 1];
    }

    /** "0.5 20261220-1530" → 0.5（2026-12-20 15:30） */
    static String showVersion(String v) {
        if (v == null) return "（未知）";
        String[] t = v.trim().split("\\s+");
        String b = t[t.length - 1];
        String when = b;
        if (b.length() >= 8) {
            when = b.substring(0, 4) + "-" + b.substring(4, 6) + "-" + b.substring(6, 8);
            if (b.length() >= 13) when += " " + b.substring(9, 11) + ":" + b.substring(11, 13);
        }
        return t.length > 1 ? t[0] + "（" + when + "）" : when;
    }

    /** 本機 APK 裏 repack.sh 寫的“版本名 打包時間”；Kewen 的更新紅點也用。 */
    static String localVersion(android.content.Context c) {
        try (InputStream in = c.getAssets().open(VERSION_ASSET)) {
            byte[] b = new byte[64];
            int n = in.read(b);
            return n <= 0 ? null : new String(b, 0, n, StandardCharsets.UTF_8).trim();
        } catch (IOException e) {
            return null;   // 加這功能以前的包：當作比網站舊
        }
    }

    // ── 檢查 ──

    private void check() {
        busy("正在連接薪典網站…");
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    JSONObject m = new JSONObject(new String(DictUpdate.get(BASE + "app.json?t=" + System.currentTimeMillis()),
                            StandardCharsets.UTF_8));
                    String ver = m.getString("version") + " " + m.getString("build");
                    String file = m.getString("file"), sha = m.getString("sha256");
                    long size = m.getLong("size");
                    if (!FILE.matcher(file).matches() || sha.length() != 64 || size <= 0 || size > MAX_FILE) {
                        throw new IOException("網站清單格式不對");
                    }
                    String local = localVersion(AppUpdate.this);
                    if (local != null && build(ver).compareTo(build(local)) <= 0) {
                        new File(getCacheDir(), "kewen-update.apk").delete();   // 已裝上：留着的安裝包沒用了
                        new File(getCacheDir(), "kewen-update.sha").delete();
                        say("已是最新版\n\n當前版本：" + showVersion(local), null, null);
                        return;
                    }
                    remote = m;
                    StringBuilder sb = new StringBuilder();
                    sb.append("有新版本：").append(showVersion(ver)).append("\n");
                    sb.append("當前版本：").append(showVersion(local)).append("\n");
                    String note = m.optString("note", "");
                    if (!note.isEmpty()) sb.append("\n").append(note).append("\n");
                    sb.append("\n需下載 ").append(DictUpdate.mb(size)).append("。覆蓋安裝，詞庫、腔調和設置都保留；裝完輸入法會重新啟動。");
                    say(sb.toString(), "下載並安裝", new Runnable() {
                        @Override public void run() { download(); }
                    });
                } catch (Exception e) {
                    fail(e);
                }
            }
        }, "meihui-app-check").start();
    }

    // ── 下載 ──

    /** 緩存裏已下載、校驗過且和清單一致的安裝包（下載校驗通過才寫 .sha）；沒有回 null。 */
    private File cached(JSONObject m) {
        try {
            File f = new File(getCacheDir(), "kewen-update.apk"), h = new File(getCacheDir(), "kewen-update.sha");
            if (!f.isFile() || !h.isFile() || f.length() != m.getLong("size")) return null;
            byte[] b = new byte[64];
            int n;
            try (InputStream in = new FileInputStream(h)) { n = in.read(b); }
            String sha = n == 64 ? new String(b, 0, 64, StandardCharsets.US_ASCII) : "";
            return sha.equals(m.getString("sha256").toLowerCase(Locale.ROOT)) ? f : null;
        } catch (Exception e) {
            return null;
        }
    }

    private void download() {
        final JSONObject m = remote;
        if (m == null) return;
        File ready = cached(m);
        if (ready != null) {   // 已下載過同一個包（例如去允許安裝後回來）：直接裝
            apk = ready;
            install();
            return;
        }
        if (!BUSY.compareAndSet(false, true)) return;
        busy("正在下載…");
        new Thread(new Runnable() {
            @Override public void run() {
                File out = new File(getCacheDir(), "kewen-update.apk");
                File shaFile = new File(getCacheDir(), "kewen-update.sha");
                shaFile.delete();
                try {
                    long size = m.getLong("size");
                    String sha = m.getString("sha256").toLowerCase(Locale.ROOT);
                    HttpURLConnection c = DictUpdate.open(BASE + m.getString("file"));
                    MessageDigest md = MessageDigest.getInstance("SHA-256");
                    long got = 0, last = 0;
                    try (InputStream in = c.getInputStream(); OutputStream os = new FileOutputStream(out)) {
                        byte[] buf = new byte[1 << 16];
                        int r;
                        while ((r = in.read(buf)) > 0) {
                            got += r;
                            if (got > size) throw new IOException("安裝包比清單寫的大");
                            md.update(buf, 0, r);
                            os.write(buf, 0, r);
                            if (got - last > (256 << 10)) {
                                last = got;
                                busy("正在下載\n\n" + DictUpdate.mb(got) + "／" + DictUpdate.mb(size));
                            }
                        }
                    } finally {
                        c.disconnect();
                    }
                    if (got != size || !DictUpdate.hex(md.digest()).equals(sha)) throw new IOException("安裝包校驗不符，可能沒下完");
                    try (OutputStream os = new FileOutputStream(shaFile)) {
                        os.write(sha.getBytes(StandardCharsets.US_ASCII));
                    }
                    apk = out;
                    ui.post(new Runnable() {
                        @Override public void run() { install(); }
                    });
                } catch (Exception e) {
                    out.delete();
                    shaFile.delete();
                    fail(e);
                } finally {
                    BUSY.set(false);
                }
            }
        }, "meihui-app-download").start();
    }

    // ── 安裝 ──

    private void install() {
        if (apk == null || !apk.isFile()) {
            check();
            return;
        }
        // 不自己問“安裝未知應用”權限：安裝包先交進系統會話，沒授權時由系統安裝器彈“去設置”，
        // 一打開開關系統安裝器就自己跳回來接着裝（2026-12-21 用戶：要像別的 App 一樣，允許的同時就彈安裝）
        busy("正在交給系統安裝…");
        new Thread(new Runnable() {
            @Override public void run() {
                PackageInstaller.Session s = null;
                try {
                    PackageInstaller pi = getPackageManager().getPackageInstaller();
                    PackageInstaller.SessionParams p = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                    p.setAppPackageName(getPackageName());
                    p.setSize(apk.length());
                    s = pi.openSession(pi.createSession(p));
                    try (InputStream in = new FileInputStream(apk); OutputStream os = s.openWrite("base.apk", 0, apk.length())) {
                        byte[] buf = new byte[1 << 16];
                        int r;
                        while ((r = in.read(buf)) > 0) os.write(buf, 0, r);
                        s.fsync(os);
                    }
                    Intent i = new Intent(AppUpdate.this, AppUpdate.class).setAction(ACTION_STATUS);
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? 0x02000000 /* FLAG_MUTABLE */ : 0);
                    s.commit(PendingIntent.getActivity(AppUpdate.this, 0, i, flags).getIntentSender());
                    s.close();
                    s = null;
                } catch (Exception e) {
                    if (s != null) s.abandon();
                    fail(e);
                }
            }
        }, "meihui-app-install").start();
    }

    private void onStatus(Intent i) {
        int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (st == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) {
                busy("請在系統彈窗裏點“更新”／“安裝”。");
                startActivity(confirm);
                return;
            }
        }
        if (st == PackageInstaller.STATUS_SUCCESS) {
            say("已更新到最新版。", null, null);
            return;
        }
        if (st == PackageInstaller.STATUS_FAILURE_ABORTED) {
            say("已取消安裝。", "重新安裝", new Runnable() {
                @Override public void run() { install(); }
            });
            return;
        }
        String msg = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
        String why = st == PackageInstaller.STATUS_FAILURE_CONFLICT || st == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE
                ? "裝不上：手機上這個客文輸入法和網站的簽名不同（可能是從別處下載的），請到薪典網站下載安裝。"
                : st == PackageInstaller.STATUS_FAILURE_STORAGE ? "手機空間不夠，清出一些再試。" : "安裝沒有完成，原來的版本照常可用。";
        say(why + (msg == null ? "" : "\n\n（" + msg + "）"), "去網站下載", new Runnable() {
            @Override public void run() {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(BASE)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                finish();
            }
        });
    }

    private void fail(Exception e) {
        String why = e instanceof java.net.UnknownHostException || e instanceof java.net.SocketTimeoutException
                || e instanceof java.net.ConnectException
                ? "連不上薪典網站，請檢查網絡後再試。"
                : "更新沒有完成，原來的版本照常可用。";
        String detail = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
        say(why + "\n\n（" + detail + "）", "重試", new Runnable() {
            @Override public void run() { check(); }
        });
    }
}
