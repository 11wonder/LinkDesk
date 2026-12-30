package com.linkdesk.viewer;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.pm.ShortcutInfo;
import android.content.pm.ShortcutManager;
import android.graphics.drawable.Icon;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.hardware.Camera;
import android.os.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import java.io.IOException;
import java.net.DatagramSocket;
import java.net.DatagramPacket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.spec.GCMParameterSpec;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.security.*;
import java.security.cert.*;
import java.util.concurrent.*;
import javax.net.ssl.*;
import org.json.JSONObject;
import okhttp3.*;
import okio.ByteString;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

public class Main extends Activity {
    static final int BG=0xff0c1425, SURFACE=0xff233855, GREEN=0xff65efd1, WHITE=0xfff2f7fc;
    LinearLayout root;
    String address="", fingerprint="", mode="", platform="";
    Camera camera;
    WebSocket socket;
    ImageView screen;
    Button connect;
    EditText pin;
    SharedPreferences prefs;
    boolean scanning, busy, online;
    float lastY;
    final ExecutorService decoder=Executors.newSingleThreadExecutor();

    String deviceId="";
    CheckBox remember;
    String tokenKey(){return "token:"+deviceId+":"+fingerprint;}
    String credential(String value) throws Exception{
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");store.load(null);
        String alias="linkdesk.trusted.v1";
        if(!store.containsAlias(alias)){
            KeyGenerator generator=KeyGenerator.getInstance("AES","AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        Key key=store.getKey(alias,null);
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        if(value!=null){
            cipher.init(Cipher.ENCRYPT_MODE,key);
            cipher.updateAAD(tokenKey().getBytes("UTF-8"));
            return ByteString.of(cipher.getIV()).hex()+":"+ByteString.of(cipher.doFinal(value.getBytes("UTF-8"))).hex();
        }
        String[] stored=prefs.getString(tokenKey(),"").split(":");
        cipher.init(Cipher.DECRYPT_MODE,key,new GCMParameterSpec(128,ByteString.decodeHex(stored[0]).toByteArray()));
        cipher.updateAAD(tokenKey().getBytes("UTF-8"));
        return new String(cipher.doFinal(ByteString.decodeHex(stored[1]).toByteArray()),"UTF-8");
    }
    void forget(){
        if(socket!=null)return;
        prefs.edit().remove(tokenKey()).remove("recent:"+deviceId).remove("address").remove("id").remove("fp").apply();
        address=fingerprint=deviceId="";home("");
    }
    void lookup(){
        EditText input=new EditText(this);input.setInputType(InputType.TYPE_CLASS_NUMBER);
        input.setHint("同一局域网内的 9 位设备 ID");
        new AlertDialog.Builder(this).setTitle("连接其他电脑").setView(input).setNegativeButton("取消",null)
          .setPositiveButton("查找",(d,i)->{
            String id=input.getText().toString();
            if(!id.matches("[0-9]{9}")){home("请输入 9 位设备 ID");return;}
            Toast.makeText(this,"正在查找 "+id,Toast.LENGTH_SHORT).show();
            decoder.execute(()->{
                String query="LinkDesk/1 "+id;
                try(DatagramSocket s=new DatagramSocket()){
                    s.setBroadcast(true);s.setSoTimeout(850);
                    byte[] buf=query.getBytes("US-ASCII");
                    for(int j=0;j<3;j++){
                        s.send(new DatagramPacket(buf,buf.length,InetAddress.getByName("255.255.255.255"),8743));
                        DatagramPacket reply=new DatagramPacket(new byte[256],256);
                        try{s.receive(reply);}catch(SocketTimeoutException e){continue;}
                        String data=new String(reply.getData(),0,reply.getLength(),"US-ASCII");
                        if(reply.getPort()!=8743||!reply.getAddress().isSiteLocalAddress()||!data.matches(query+" [A-F0-9]{64}"))continue;
                        String fp=data.substring(query.length()+1);
                        String uri="https://"+reply.getAddress().getHostAddress()+":8742#"+fp+"-"+id;
                        runOnUiThread(()->{
                            if(isDestroyed()||isFinishing()||socket!=null||scanning)return;
                            if(uri.equals(prefs.getString("recent:"+id,""))){accept(uri);return;}
                            new AlertDialog.Builder(this).setTitle("核对设备 "+id)
                              .setMessage("请确认电脑上显示的校验码是 "+fp.substring(0,8)+"，不一致请取消。")
                              .setNegativeButton("取消",null).setPositiveButton("一致，继续",(a,b)->accept(uri)).show();
                        });
                        return;
                    }
                }catch(IOException ignored){}
                runOnUiThread(()->{if(!isDestroyed()&&socket==null&&!scanning)home("未找到设备，请检查网络和共享状态，或使用扫码连接。");});
            });
        }).show();
    }

    public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setGravity(Gravity.CENTER);
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());
            return i;
        });
        setContentView(root);
        prefs=getSharedPreferences("host",MODE_PRIVATE);
        deviceId=prefs.getString("id","");
        address=prefs.getString("address","");
        fingerprint=prefs.getString("fp","");
        home("");
    }
    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    TextView label(String t,int size,int color){
        TextView v=new TextView(this);v.setText(t);v.setTextSize(size);v.setTextColor(color);
        v.setLineSpacing(dp(4),1);v.setPadding(dp(8),dp(8),dp(8),dp(8));return v;
    }
    Button button(String title,boolean primary,Runnable action){
        Button b=new Button(this);
        b.setMinWidth(dp(70));b.setMinHeight(dp(48));b.setText(title);b.setAllCaps(false);b.setTextSize(15);b.setTextColor(primary?BG:WHITE);
        GradientDrawable bg=new GradientDrawable();bg.setColor(primary?GREEN:SURFACE);bg.setCornerRadius(dp(12));b.setBackground(bg);
        b.setOnClickListener(v->action.run());return b;
    }
    void add(LinearLayout col,View v){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(5),0,dp(5));col.addView(v,lp);
    }
    void addToHome(){
        String id="linkdesk-home";
        try{
            ShortcutManager manager=getSystemService(ShortcutManager.class);
            if(manager!=null && manager.isRequestPinShortcutSupported()){
                for(ShortcutInfo pinned:manager.getPinnedShortcuts()){
                    if(id.equals(pinned.getId())){
                        Toast.makeText(this,"主屏幕已有 LinkDesk 快捷方式",Toast.LENGTH_LONG).show();
                        return;
                    }
                }
                Intent launch=Intent.makeMainActivity(new ComponentName(this,Main.class));
                ShortcutInfo shortcut=new ShortcutInfo.Builder(this,id)
                    .setShortLabel("LinkDesk")
                    .setIcon(Icon.createWithResource(this,getApplicationInfo().icon))
                    .setIntent(launch).build();
                if(manager.requestPinShortcut(shortcut,null))return;
            }
        }catch(IllegalStateException | SecurityException ignored){
            // Some launchers or managed profiles only allow manual placement.
        }
        new AlertDialog.Builder(this).setTitle("添加到主屏幕")
            .setMessage("请打开手机的应用列表，长按 LinkDesk 图标，再拖到主屏幕。")
            .setPositiveButton("知道了",null).show();
    }
    void guide(){
        new AlertDialog.Builder(this).setTitle("使用说明")
            .setMessage("同一 Wi-Fi\n电脑选「同一 Wi-Fi」并开始共享，用本应用扫码，再输入固定密码或配对码。同一局域网也可以输入设备 ID，核对校验码。记住设备后可一键连接，修改固定密码会撤销所有授权。\n\n外出连接\n电脑选「公司外网」并完成登记后，扫描外网二维码，核对域名，再输入固定密码。出门前先用手机流量试连，保持电脑唤醒。\n\n触控操作\n横屏查看更清楚。点按是左键，连点两次可双击。选中右键、拖动或滚动后，再点一次退出。左右滑动工具栏可找到更多按键。\n\n无法连接\n检查电脑是否睡眠或已被其他设备控制。手机切到后台会自动断开，回到应用后可重新输入配对码。")
            .setPositiveButton("知道了",null).show();
    }
    android.webkit.WebView companyView;
    void companyPrompt(){
        EditText input=new EditText(this);
        input.setHint("公司地址或完整邀请链接");
        input.setText(prefs.getString("company",""));
        input.setSingleLine();
        input.setSelectAllOnFocus(true);
        new AlertDialog.Builder(this).setTitle("公司外网")
            .setMessage("首次请扫码或粘贴电脑生成的邀请链接，之后直接打开公司地址。")
            .setView(input).setNegativeButton("取消",null)
            .setPositiveButton("继续",(d,i)->openCompany(input.getText().toString().trim())).show();
    }
    void openCompany(String value){
        if(socket!=null)return;
        if(!value.contains("://"))value="https://"+value;
        if(!value.matches("https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?/?(#[0-9]{9}[.][a-f0-9]{32}[.][a-f0-9]{64})?")){
            home("地址格式无效，请核对公司 HTTPS 域名或邀请链接。");return;
        }
        HttpUrl parsed=HttpUrl.parse(value);
        if(parsed==null){home("无法识别公司地址");return;}
        String base=parsed.newBuilder().fragment(null).build().toString();
        home("");
        if(base.equals(prefs.getString("company",""))){showCompany(parsed.toString(),base);return;}
        new AlertDialog.Builder(this).setTitle("核对公司域名")
          .setMessage("请与公司负责人核对网址，确认无误后才输入固定密码。\n\n"+base)
          .setNegativeButton("取消",null).setPositiveButton("确认打开",(a,b)->showCompany(parsed.toString(),base)).show();
    }
    void showCompany(String url,String base){
        prefs.edit().putString("company",base).apply();
        root.removeAllViews();
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        top.addView(button("返回",false,()->home("")));
        top.addView(label(HttpUrl.parse(base).host(),13,GREEN),new LinearLayout.LayoutParams(0,-2,1));
        root.addView(top,-1,-2);
        companyView=new android.webkit.WebView(this);
        android.webkit.WebSettings config=companyView.getSettings();
        config.setAllowFileAccess(false);config.setAllowContentAccess(false);
        config.setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        config.setJavaScriptEnabled(true);config.setDomStorageEnabled(true);
        companyView.setWebViewClient(new android.webkit.WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(android.webkit.WebView v,android.webkit.WebResourceRequest r){
                return !r.getUrl().toString().startsWith(base);
            }
        });
        root.addView(companyView,new LinearLayout.LayoutParams(-1,0,1));
        companyView.loadUrl(url);
    }
    void closeCompany(){
        if(companyView!=null){
            root.removeView(companyView);companyView.stopLoading();companyView.destroy();companyView=null;
        }
    }
    void home(String error){
        closeCompany();
        scanning=false;online=false;mode="";release();
        if(socket!=null){socket.close(1000,"bye");socket=null;}
        root.removeAllViews();
        ScrollView scroll=new ScrollView(this);
        LinearLayout col=new LinearLayout(this);col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(22),dp(22),dp(22),dp(22));scroll.addView(col);
        root.addView(scroll,Math.min(dp(480),getResources().getDisplayMetrics().widthPixels),-2);
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo=new ImageView(this);logo.setImageResource(getApplicationInfo().icon);
        top.addView(logo,dp(34),dp(34));
        TextView name=label("LinkDesk",22,WHITE);name.setTypeface(Typeface.DEFAULT_BOLD);
        top.addView(name,new LinearLayout.LayoutParams(0,-2,1));
        Button help=button("使用说明",false,this::guide);help.setTextSize(13);top.addView(help);
        add(col,top);
        boolean fresh=address.isEmpty();
        boolean quick=!fresh&&!deviceId.isEmpty()&&prefs.contains(tokenKey());
        if(!error.isEmpty())add(col,label(error,15,0xffffad90));
        if(fresh){
            ImageView art=new ImageView(this);
            art.setImageResource(getResources().getIdentifier("devices","drawable",getPackageName()));
            art.setScaleType(ImageView.ScaleType.FIT_CENTER);
            col.addView(art,-1,Math.min(dp(224),getResources().getDisplayMetrics().heightPixels/3));
        }
        LinearLayout card=new LinearLayout(this);card.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable panel=new GradientDrawable();panel.setColor(0xff152139);panel.setCornerRadius(dp(20));card.setBackground(panel);
        card.setPadding(dp(16),dp(14),dp(16),dp(16));add(col,card);
        TextView heading=label(fresh?"连接电脑":deviceId.isEmpty()?"输入配对码":"设备  "+deviceId,23,WHITE);heading.setTypeface(Typeface.DEFAULT_BOLD);add(card,heading);
        if(fresh){
            add(card,label("1    手机和电脑连接同一 Wi-Fi\n2    电脑打开 LinkDesk，点「开始共享」\n3    扫码或输入 ID，验证密码",15,0xffcadbf1));
            add(card,button("扫码连接电脑",true,this::scan));
        }else{
            add(card,label((address.startsWith("https://100.")||fingerprint.isEmpty()?"外出连接":"局域网")+"   ·   "+address.split("/")[2],14,GREEN));
            pin=new EditText(this);pin.setHint("固定密码或临时配对码");
            pin.setTextColor(WHITE);pin.setHintTextColor(0xffa9bbd5);pin.setTextSize(17);
            pin.setGravity(Gravity.CENTER);pin.setMinHeight(dp(56));pin.setBackgroundColor(BG);
            pin.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
            pin.setFilters(new InputFilter[]{new InputFilter.LengthFilter(128)});
            pin.setSingleLine();pin.setOnEditorActionListener((a,b,c)->{if(connect.isEnabled())join();return true;});
            if(quick)add(card,button("一键连接",true,()->join(true)));
            add(card,pin);
            remember=new CheckBox(this);remember.setText("记住此设备 30 天（仅限私人手机）");
            remember.setTextColor(WHITE);if(!deviceId.isEmpty())add(card,remember);
            connect=button(quick?"使用密码连接":"连接桌面",!quick,this::join);add(card,connect);
            add(card,button("重新扫码",false,this::scan));
            add(col,button("忘记这台电脑",false,this::forget));
        }
        add(card,button("局域网 · 输入设备 ID",false,this::lookup));
        add(card,button("公司外网",false,this::companyPrompt));
        if(prefs.contains("company"))add(card,button("打开常用外网设备",false,()->openCompany(prefs.getString("company",""))));
        for(String k:prefs.getAll().keySet()){
            if(!k.startsWith("recent:")||k.equals("recent:"+deviceId))continue;
            String uri=prefs.getString(k,"");
            add(col,button("常用电脑   "+k.substring(7),false,()->{
                if(socket!=null)return;
                accept(uri);
                if(prefs.contains(tokenKey()))join(true);
            }));
        }
        add(col,button("添加到主屏幕",false,this::addToHome));
        add(col,label(fresh?"使用公司外网时，首次扫码或粘贴邀请链接。":"仅固定密码可授权快捷连接。选择忘记可移除本机保存的授权。",14,0xffafc1d4));
    }
    void release(){
        if(camera!=null){camera.setPreviewCallback(null);camera.stopPreview();camera.release();camera=null;}
    }
    void scan(){
        if(socket!=null)return;
        if(checkSelfPermission("android.permission.CAMERA")!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{"android.permission.CAMERA"},1);return;
        }
        root.removeAllViews();scanning=true;
        root.addView(label("对准 LinkDesk 共享二维码",18,GREEN));
        SurfaceView preview=new SurfaceView(this);
        root.addView(preview,new LinearLayout.LayoutParams(-1,0,1));
        root.addView(label("电脑点击「开始共享」后会显示二维码",14,WHITE));
        root.addView(button("取消",false,()->home("")));
        preview.getHolder().addCallback(new SurfaceHolder.Callback(){
            public void surfaceCreated(SurfaceHolder h){
                try{
                    camera=Camera.open();
                    Camera.Parameters p=camera.getParameters();
                    if(p.getSupportedFocusModes().contains("continuous-picture"))p.setFocusMode("continuous-picture");
                    camera.setParameters(p);camera.setPreviewDisplay(h);
                    camera.setPreviewCallback((data,c)->decode(data,c));
                }catch(Exception e){root.post(()->home("无法打开相机，请检查权限。"));}
            }
            public void surfaceChanged(SurfaceHolder h,int f,int w,int height){
                if(camera==null)return;
                Camera.CameraInfo info=new Camera.CameraInfo();Camera.getCameraInfo(0,info);
                camera.setDisplayOrientation((info.orientation+360-getWindowManager().getDefaultDisplay().getRotation()*90)%360);
                camera.startPreview();
            }
            public void surfaceDestroyed(SurfaceHolder h){release();}
        });
    }
    void decode(byte[] data,Camera c){
        if(busy||!scanning||data==null)return;
        busy=true;
        Camera.Size s=c.getParameters().getPreviewSize();
        decoder.execute(()->{
            try{
                PlanarYUVLuminanceSource src=new PlanarYUVLuminanceSource(data,s.width,s.height,0,0,s.width,s.height,false);
                String code=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src))).getText();
                runOnUiThread(()->{if(scanning&&camera==c)accept(code);});
            }catch(Exception ignored){}finally{runOnUiThread(()->busy=false);}
        });
    }
    void accept(String code){
        if(socket!=null)return;
        if(code.startsWith("https://")&&code.contains("#")&&code.substring(code.indexOf("#")).contains(".")){openCompany(code);return;}
        String id="";
        if(code.matches("https://[0-9.]+:8742#[A-F0-9]{64}-[0-9]{9}")){
            id=code.substring(code.length()-9);
            code=code.substring(0,code.length()-10);
        }
        if(!code.matches("https?://[0-9.]+:8742(#[A-F0-9]{64})?")){home("请扫描新版 LinkDesk 二维码。");return;}
        String[] parts=code.split("#");
        HttpUrl url=HttpUrl.parse(parts[0]);
        if(url==null){home("地址无效");return;}
        String ip=url.host();
        boolean lan=ip.matches("(10|192[.]168|172[.](1[6-9]|2[0-9]|3[01]))[.].+");
        boolean vpn=ip.matches("100[.](6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])[.].+");
        if(!(url.isHttps()&&(lan||vpn)&&parts.length==2||!url.isHttps()&&vpn&&parts.length==1)){
            home("请扫描新版电脑端显示的二维码。");return;
        }
        deviceId=id;address=parts[0];fingerprint=parts.length==2?parts[1]:"";
        home("");if(prefs.contains(tokenKey()))return;pin.requestFocus();
        pin.post(()->getSystemService(android.view.inputmethod.InputMethodManager.class).showSoftInput(pin,1));
    }
    public void onRequestPermissionsResult(int code,String[] names,int[] results){
        if(results.length>0&&results[0]==0)scan();else home("请在系统设置中允许相机权限以便扫码。");
    }
    void join(){join(false);}
    void join(boolean quick){
        if(socket!=null)return;
        String value=pin.getText().toString();
        if(quick)try{value=credential(null);}catch(Exception e){
            prefs.edit().remove(tokenKey()).apply();home("授权已失效，请输入固定密码");return;
        }
        if(value.isEmpty()){pin.setError("请输入密码");return;}
        if(deviceId.isEmpty()&&!value.matches("[0-9]{10}")){pin.setError("旧版电脑仅支持 10 位临时配对码");return;}
        final String secret=deviceId.isEmpty()?value:"{\"id\":\""+deviceId+"\",\"secret\":"+JSONObject.quote(value)+",\"quick\":"+quick+",\"remember\":"+remember.isChecked()+"}";
        connect.setEnabled(false);connect.setText("连接中…");
        getSystemService(android.view.inputmethod.InputMethodManager.class).hideSoftInputFromWindow(pin.getWindowToken(),0);
        OkHttpClient.Builder builder=new OkHttpClient.Builder().proxy(java.net.Proxy.NO_PROXY)
            .followRedirects(false).connectTimeout(7,TimeUnit.SECONDS);
        final String expected=fingerprint;
        if(!expected.isEmpty())try{
            X509TrustManager trust=new X509TrustManager(){
                public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
                public void checkClientTrusted(X509Certificate[] chain,String auth)throws CertificateException{throw new CertificateException();}
                public void checkServerTrusted(X509Certificate[] chain,String auth)throws CertificateException{
                    try{
                        chain[0].checkValidity();
                        if(!ByteString.of(chain[0].getEncoded()).sha256().hex().equalsIgnoreCase(expected))throw new CertificateException();
                    }catch(Exception e){throw new CertificateException(e);}
                }
            };
            SSLContext ctx=SSLContext.getInstance("TLS");ctx.init(null,new TrustManager[]{trust},null);
            builder.sslSocketFactory(ctx.getSocketFactory(),trust);
        }catch(Exception e){home("证书初始化失败");return;}
        Request req=new Request.Builder().url(address+"/session").header("Origin",address).build();
        socket=builder.build().newWebSocket(req,new WebSocketListener(){
            public void onOpen(WebSocket w,Response response){w.send(secret);}
            void fail(WebSocket w,String msg){runOnUiThread(()->{if(socket==w)home(msg);});}
            public void onFailure(WebSocket w,Throwable t,Response r){fail(w,"连接失败，请检查网络。电脑重新共享后请再次扫码。");}
            public void onClosing(WebSocket w,int code,String msg){fail(w,"电脑已断开");}
            public void onMessage(WebSocket w,String text){
                try{
                    JSONObject m=new JSONObject(text);
                    if(m.has("error")){
                        String reason=m.getString("error");
                        if(quick&&reason.contains("不正确"))runOnUiThread(()->{if(socket==w)prefs.edit().remove(tokenKey()).apply();});
                        fail(w,reason);return;
                    }
                    runOnUiThread(()->{if(socket==w){platform=m.optString("os");
                        String token=m.optString("remembered","");
                        if(token.matches("[a-f0-9]{64}"))try{
                            prefs.edit().putString(tokenKey(),credential(token)).apply();
                        }catch(Exception ex){Toast.makeText(Main.this,"本机无法保存授权",Toast.LENGTH_LONG).show();}
                        showDesktop();}});
                }catch(Exception e){fail(w,"无法读取电脑信息");}
            }
            public void onMessage(WebSocket w,ByteString bytes){
                byte[] raw=bytes.toByteArray();
                Bitmap bitmap=BitmapFactory.decodeByteArray(raw,0,raw.length);
                runOnUiThread(()->{if(socket==w&&online){screen.setImageBitmap(bitmap);send("frame","low",true);}});
            }
        });
    }
    void send(String op,Object... args){
        if(socket==null)return;
        try{
            JSONObject msg=new JSONObject().put("op",op);
            for(int i=0;i<args.length;i+=2)msg.put((String)args[i],args[i+1]);
            socket.send(msg.toString());
        }catch(Exception e){home("发送失败");}
    }
    void showDesktop(){
        if(!deviceId.isEmpty())prefs.edit().putString("recent:"+deviceId,address+"#"+fingerprint+"-"+deviceId).apply();
        prefs.edit().putString("id",deviceId).putString("address",address).putString("fp",fingerprint).apply();
        pin.setText("");online=true;root.removeAllViews();
        LinearLayout header=new LinearLayout(this);header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(10),dp(4),dp(10),dp(4));
        header.addView(label("●  "+platform+"  ·  已连接",14,GREEN),new LinearLayout.LayoutParams(0,-2,1));
        header.addView(button("说明",false,this::guide));
        Button leave=button("断开",false,()->home(""));leave.setTextColor(0xffffb0a3);
        header.addView(leave);root.addView(header,-1,-2);
        screen=new ImageView(this);screen.setScaleType(ImageView.ScaleType.FIT_CENTER);
        root.addView(screen,new LinearLayout.LayoutParams(-1,0,1));
        screen.setOnTouchListener((v,e)->touch(e));
        HorizontalScrollView strip=new HorizontalScrollView(this);
        LinearLayout bar=new LinearLayout(this);strip.addView(bar);root.addView(strip,-1,-2);
        bar.addView(button("键盘",true,()->{
            EditText input=new EditText(this);input.setHint("输入文字");
            input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(500)});
            new AlertDialog.Builder(this).setView(input).setPositiveButton("发送",(d,i)->send("text","text",input.getText().toString()))
                .setNegativeButton("取消",null).show();
        }));
        for(String title:new String[]{"右键","拖动","滚动"}){
            bar.addView(button(title,false,()->{
                mode=mode.equals(title)?"":title;
                mark(bar);
            }));
        }
        bar.addView(button("回车",false,()->send("key","key","enter")));
        bar.addView(button("退格",false,()->send("key","key","backspace")));
        bar.addView(button("Esc",false,()->send("key","key","esc")));
        bar.setPadding(dp(6),dp(6),dp(6),dp(8));
        for(int i=0;i<bar.getChildCount();i++){
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,-2);
            lp.setMargins(dp(3),0,dp(3),0);bar.getChildAt(i).setLayoutParams(lp);
        }
        send("frame","low",true);
    }
    void mark(LinearLayout bar){
        for(int i=1;i<=3;i++){
            Button b=(Button)bar.getChildAt(i);
            boolean selected=b.getText().toString().equals(mode);
            b.setTextColor(selected?BG:WHITE);
            ((GradientDrawable)b.getBackground()).setColor(selected?GREEN:SURFACE);
            b.setSelected(selected);
        }
    }
    boolean touch(MotionEvent e){
        if(screen.getDrawable()==null)return true;
        Matrix inverse=new Matrix();screen.getImageMatrix().invert(inverse);
        float[] point={e.getX(),e.getY()};inverse.mapPoints(point);
        double x=point[0]/screen.getDrawable().getIntrinsicWidth(),y=point[1]/screen.getDrawable().getIntrinsicHeight();
        int action=e.getActionMasked();
        if(action==MotionEvent.ACTION_DOWN&&(x<0||x>1||y<0||y>1))return false;
        int b=mode.equals("右键")?2:0;
        if(mode.equals("滚动")){
            if(action==0){lastY=e.getY();send("move","x",x,"y",y);}
            int n=(int)((e.getY()-lastY)/dp(12));
            if(n!=0){send("wheel","n",n);lastY=e.getY();}
        }else if(mode.equals("拖动")){
            if(action==0||action==1||action==2||action==3)send(action==0?"down":action==2?"move":"up","x",x,"y",y);
        }else if(action==MotionEvent.ACTION_UP){
            send("down","x",x,"y",y,"button",b);send("up","x",x,"y",y,"button",b);
        }
        return true;
    }
    public void onBackPressed(){if(companyView!=null||scanning||socket!=null)home("");else super.onBackPressed();}
    protected void onPause(){if(scanning)home("");super.onPause();}
    protected void onStop(){if(companyView!=null||socket!=null)home("");super.onStop();}
    protected void onDestroy(){closeCompany();release();decoder.shutdownNow();super.onDestroy();}
}
