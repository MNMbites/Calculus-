package com.calculustrend.app;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
public class MainActivity extends Activity {
@Override public void onCreate(Bundle state) { super.onCreate(state); WebView web=new WebView(this); web.getSettings().setJavaScriptEnabled(true); web.getSettings().setAllowFileAccess(false); web.getSettings().setAllowContentAccess(false); setContentView(web); web.loadUrl("file:///android_asset/index.html"); }
}