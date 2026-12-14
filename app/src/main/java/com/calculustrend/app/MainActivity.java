package com.calculustrend.app;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.JavascriptInterface;
import java.net.URL;
import java.net.HttpURLConnection;
import java.io.ByteArrayOutputStream;
public class MainActivity extends Activity {
@Override public void onCreate(Bundle state) { super.onCreate(state); WebView web=new WebView(this); web.getSettings().setJavaScriptEnabled(true); web.getSettings().setAllowFileAccess(false); web.getSettings().setAllowContentAccess(false); web.setWebViewClient(new WebViewClient(){@Override public boolean shouldOverrideUrlLoading(WebView v,String url){return true;}}); web.addJavascriptInterface(new Feed(),"Market"); setContentView(web); web.loadUrl("file:///android_asset/index.html"); }
public class Feed {
@JavascriptInterface public String savedServer(){return getPreferences(0).getString("server","http://192.168.68.61:8765");}
@JavascriptInterface public String snapshot(String base) {
HttpURLConnection c=null;
try {
 URL u=new URL(base);
 String h=u.getHost();
 if(!u.getProtocol().equals("http") || u.getPort()!=8765 || u.getUserInfo()!=null || u.getQuery()!=null || u.getRef()!=null || !(u.getPath().isEmpty()||u.getPath().equals("/"))) return "{\"error\":\"Use http://PC-IP:8765\"}";
 String[] parts=h.split("\\."); if(parts.length!=4)return "{}";
 int[] a=new int[4];for(int i=0;i<4;i++){if(!parts[i].matches("[0-9]{1,3}"))return "{}";a[i]=Integer.parseInt(parts[i]);if(a[i]>255)return "{}";}
 if(!(a[0]==10 || a[0]==192&&a[1]==168 || a[0]==172&&a[1]>=16&&a[1]<=31))return "{\"error\":\"Private LAN IPv4 required\"}";
 getPreferences(0).edit().putString("server",base).apply();
 c=(HttpURLConnection)new URL("http://"+h+":8765/candles").openConnection(java.net.Proxy.NO_PROXY);c.setInstanceFollowRedirects(false);c.setConnectTimeout(5000);c.setReadTimeout(15000);
 if(c.getResponseCode()!=200)return "{\"error\":\"PC server HTTP "+c.getResponseCode()+"\"}";
 try(java.io.InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1){out.write(b,0,n);if(out.size()>100000)return "{}";}return out.toString("UTF-8");}
 }catch(Exception e){return new org.json.JSONObject(java.util.Collections.singletonMap("error", e.getClass().getSimpleName()+": "+String.valueOf(e.getMessage()))).toString();}finally{if(c!=null)c.disconnect();}
}
}
}