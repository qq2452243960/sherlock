package cn.pppyl.sherlock;

import android.app.*;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.webkit.*;
import android.widget.*;
import android.view.*;
import android.Manifest;

public final class MainActivity extends Activity {
    private WebView web;
    private TextView status;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable awaitReady = new Runnable() {
        public void run() {
            if (!SherlockService.error.isEmpty()) { status.setText(SherlockService.error); return; }
            if (SherlockService.url.isEmpty()) { handler.postDelayed(this, 250); return; }
            CookieManager.getInstance().setCookie(SherlockService.url, "sherlock_mobile=" + SherlockService.token + "; Path=/; HttpOnly; SameSite=Strict", value -> web.loadUrl(SherlockService.url));
        }
    };
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().setStatusBarColor(0xff17263b);
        getWindow().setNavigationBarColor(0xfff4f7fc);
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); root.setFitsSystemWindows(true);
        LinearLayout toolbar = new LinearLayout(this); toolbar.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(this); title.setText("Sherlock"); title.setTextSize(18); title.setPadding(20, 12, 0, 12);
        toolbar.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        Button menu = new Button(this); menu.setText("⋮"); menu.setContentDescription("应用菜单");
        toolbar.addView(menu, new LinearLayout.LayoutParams((int)(48 * getResources().getDisplayMetrics().density), -2));
        menu.setOnClickListener(v -> { PopupMenu popup = new PopupMenu(this, v); onCreateOptionsMenu(popup.getMenu()); popup.setOnMenuItemClickListener(this::onOptionsItemSelected); popup.show(); });
        root.addView(toolbar);
        status = new TextView(this); status.setText("正在启动本机服务…"); status.setPadding(24, 32, 24, 32); root.addView(status);
        web = new WebView(this); web.setBackgroundColor(0xfff4f7fc);
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1)); setContentView(root);
        web.getSettings().setJavaScriptEnabled(true); web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false); web.getSettings().setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView view, String url) { status.setVisibility(View.GONE); }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) { status.setText("页面加载失败，请从菜单重新加载。"); status.setVisibility(View.VISIBLE); }
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                Uri local = Uri.parse(SherlockService.url);
                if ("http".equals(uri.getScheme()) && "127.0.0.1".equals(uri.getHost())
                        && local.getPort() > 0 && uri.getPort() == local.getPort()) {
                    return false;
                }
                if ("https".equals(uri.getScheme())) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (ActivityNotFoundException ignored) {
                        Toast.makeText(MainActivity.this, "未找到可打开外部链接的应用", Toast.LENGTH_SHORT).show();
                    }
                }
                return true;
            }
        });
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        Intent service = new Intent(this, SherlockService.class);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service); else startService(service);
        handler.post(awaitReady);
    }
    @Override public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(0, 1, 0, "重新加载"); menu.add(0, 2, 1, "停止并退出"); return true;
    }
    @Override public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1) web.reload();
        if (item.getItemId() == 2) { stopService(new Intent(this, SherlockService.class)); finish(); }
        return true;
    }
    @Override public void onBackPressed() { if (web.canGoBack()) web.goBack(); else moveTaskToBack(true); }
    @Override public void onDestroy() {
        handler.removeCallbacks(awaitReady);
        web.destroy();
        super.onDestroy();
    }
}
