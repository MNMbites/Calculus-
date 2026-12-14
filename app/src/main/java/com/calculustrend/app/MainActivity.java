package com.calculustrend.app;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.JavascriptInterface;
import java.net.URL;
import java.net.URLEncoder;
import javax.net.ssl.HttpsURLConnection;
import java.io.ByteArrayOutputStream;
public class MainActivity extends Activity {
@Override public void onCreate(Bundle state) { super.onCreate(state); WebView web=new WebView(this); web.getSettings().setJavaScriptEnabled(true); web.getSettings().setAllowFileAccess(false); web.getSettings().setAllowContentAccess(false); web.addJavascriptInterface(new Feed(),"Market"); setContentView(web); web.loadUrl("file:///android_asset/index.html"); }
public class Feed {
@JavascriptInterface public String candles(String interval,String key) {
if(!interval.matches("15min|1h|4h") || key.length()>200) return "{}";
HttpsURLConnection c=null;
try { c=(HttpsURLConnection)new URL("https://api.twelvedata.com/time_series?symbol=XAU%2FUSD&interval="+interval+"&outputsize=8&timezone=UTC&apikey="+URLEncoder.encode(key,"UTF-8")).openConnection(); c.setInstanceFollowRedirects(false); c.setConnectTimeout(10000); c.setReadTimeout(10000); if(c.getResponseCode()!=200) return "{\"status\":\"error\",\"message\":\"HTTP "+c.getResponseCode()+"\"}"; try(java.io.InputStream in=c.getInputStream(); ByteArrayOutputStream out=new ByteArrayOutputStream()){byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1){out.write(b,0,n);if(out.size()>100000) return "{}";}return out.toString("UTF-8");} } catch(Exception e){return "{\"status\":\"error\",\"message\":\"Network unavailable\"}";} finally {if(c!=null)c.disconnect();}
}
}
}