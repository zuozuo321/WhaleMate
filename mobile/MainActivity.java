package cn.whalemate.companion;

import android.app.Activity;
import android.app.AlertDialog;
import android.media.MediaPlayer;
import android.os.*;
import android.view.*;
import android.widget.*;
import android.graphics.drawable.GradientDrawable;
import android.content.SharedPreferences;
import android.text.InputType;
import java.net.*;
import java.io.*;
import java.util.UUID;
import java.util.concurrent.*;
import org.json.*;

public class MainActivity extends Activity {
    final int blue=0xff356ddd, ink=0xff24324a, sea=0xfff2f7ff;
    final ExecutorService network=Executors.newSingleThreadExecutor();
    final Handler handler=new Handler(Looper.getMainLooper());
    SharedPreferences prefs;
    LinearLayout root,feed;
    ScrollView scroll;
    TextView status,title;
    EditText input,host,code;
    Button send;
    boolean active,waiting,chat;
    String last="", pending="", requestId="";
    int generation, cid, limit=80, listenId, awaiting, latest, playback;
    JSONArray chats=new JSONArray();
    MediaPlayer player;
    Button session, stopAudio;
    CheckBox voice;
    final ExecutorService mediaNetwork=Executors.newSingleThreadExecutor();

    void chooseChat(){
        if(waiting || chats.length()==0)return;
        String[] names=new String[chats.length()];
        for(int i=0;i<names.length;i++)names[i]=chats.optJSONObject(i).optString("title");
        new AlertDialog.Builder(this).setTitle("电脑会话").setItems(names,(dialog,index)->{
            if(input.length()>0){
                Toast.makeText(this,"请先发送或清空草稿",Toast.LENGTH_SHORT).show();
                return;
            }
            generation++;
            waiting=false;
            send.setEnabled(true);
            stopPlayback();
            cid=chats.optJSONObject(index).optInt("id");
            limit=80;
            last="";
            latest=0;
            pending="";
            feed.removeAllViews();
            request(false);
        }).show();
    }

    void stopPlayback(){
        playback++;
        awaiting=listenId=0;
        if(player!=null){player.release();player=null;}
        if(stopAudio!=null)stopAudio.setEnabled(false);
    }

    void listen(int id,boolean ready){
        stopPlayback();
        stopAudio.setEnabled(true);
        if(!ready){
            awaiting=listenId=id;
            request(false);
            return;
        }
        int current=playback;
        int conversation=cid;
        String ip=prefs.getString("host","");
        String credential=prefs.getString("token","");
        mediaNetwork.execute(()->{
            File audio=null;
            try{
                JSONObject data=new JSONObject().put("cid",conversation).put("token",credential).put("download",id);
                HttpURLConnection c=(HttpURLConnection)new URL("http://"+ip+":38621/chat").openConnection();
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(6000);
                c.setReadTimeout(30000);
                c.setDoOutput(true);
                c.setRequestMethod("POST");
                try{
                    try(OutputStream stream=c.getOutputStream()){stream.write(data.toString().getBytes("UTF-8"));}
                    if(!c.getContentType().startsWith("audio/"))throw new IOException();
                    audio=File.createTempFile("wm-",".audio",getCacheDir());
                    try(InputStream in=c.getInputStream();OutputStream out=new FileOutputStream(audio)){
                        byte[] buffer=new byte[32768];
                        int n;
                        while((n=in.read(buffer))!=-1)out.write(buffer,0,n);
                    }
                }finally{c.disconnect();}
                File f=audio;
                handler.post(()->{
                    try{
                        if(current!=playback||!active)return;
                        player=new MediaPlayer();
                        player.setDataSource(f.getAbsolutePath());
                        player.setOnPreparedListener(MediaPlayer::start);
                        player.setOnCompletionListener(p->stopPlayback());
                        player.setOnErrorListener((p,a,b)->{stopPlayback();return true;});
                        player.prepareAsync();
                    }catch(Exception ex){stopPlayback();}
                    finally{f.delete();}
                });
            }catch(Exception ex){
                if(audio!=null)audio.delete();
                handler.post(()->{
                    if(playback==current){
                        stopPlayback();
                        Toast.makeText(this,"音频获取失败，请重试",Toast.LENGTH_SHORT).show();
                    }
                });
            }
        });
    }

    void sync(JSONObject reply){
        cid=reply.optInt("cid");
        chats=reply.optJSONArray("chats");
        if(chats==null){status.setText("请升级电脑端到 2.2.1");chats=new JSONArray();return;}
        for(int i=0;i<chats.length();i++){
            JSONObject item=chats.optJSONObject(i);
            if(item.optInt("id")==cid)session.setText("会话 ▾  "+item.optString("title"));
        }
        String media=reply.optString("media");
        status.setText(!media.isEmpty()?media:reply.optBoolean("busy")?"正在回复…":"已连接 · 共享电脑记忆");
        JSONArray list=reply.optJSONArray("messages");
        draw(list);
        int previous=latest;
        latest=-1;
        for(int i=0;i<list.length();i++){
            JSONObject row=list.optJSONObject(i);
            int id=row.optInt("id");
            latest=Math.max(latest,id);
            if(id>0 && id==awaiting && row.optBoolean("audio"))listen(id,true);
            else if(id>0 && id>previous && previous!=0 && i==list.length()-1 && awaiting==0){
                if(row.optBoolean("audio"))listen(id,true);
                else if(voice.isChecked() && row.optBoolean("speak") && media.isEmpty())listen(id,false);
            }
        }
    }

    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    GradientDrawable shape(int color){
        GradientDrawable bg=new GradientDrawable();
        bg.setCornerRadius(dp(18));
        bg.setColor(color);
        return bg;
    }
    TextView label(String text,int size,int color){
        TextView v=new TextView(this);
        v.setText(text);
        v.setTextSize(size);
        v.setTextColor(color);
        v.setPadding(dp(12),dp(10),dp(12),dp(10));
        return v;
    }
    Button button(String text,View.OnClickListener action){
        Button b=new Button(this);
        b.setText(text);
        b.setTextColor(-1);
        b.setBackground(shape(blue));
        b.setOnClickListener(action);
        return b;
    }
    EditText field(String hint){
        EditText e=new EditText(this);
        e.setHint(hint);
        e.setTextSize(16);
        e.setTextColor(ink);
        e.setBackground(shape(-1));
        e.setPadding(dp(14),dp(14),dp(14),dp(14));
        return e;
    }
    LinearLayout column(){
        LinearLayout v=new LinearLayout(this);
        v.setOrientation(LinearLayout.VERTICAL);
        return v;
    }
    void show(boolean paired){
        generation++;
        stopPlayback();
        cid=latest=0;
        chat=paired;
        last="";
        waiting=false;
        root=column();
        root.setPadding(dp(14),dp(14),dp(14),dp(12));
        root.setBackgroundColor(sea);
        setContentView(root);
        LinearLayout header=new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon=new ImageView(this);
        icon.setImageResource(R.drawable.whale);
        header.addView(icon,dp(48),dp(48));
        title=label(paired?"蓝色大肥鱼":"连接电脑",21,ink);
        header.addView(title,0,-2);
        ((LinearLayout.LayoutParams)title.getLayoutParams()).weight=1;
        root.addView(header);
        status=label(paired?"正在连接…":"打开电脑端的「手机协同」，两端登录同一个 Tailscale 网络。",14,blue);
        root.addView(status);
        if(!paired){
            host=field("电脑地址，例如 100.80.1.2");
            host.setSingleLine();
            host.setText(prefs.getString("host",""));
            root.addView(host);
            root.addView(new Space(this),1,dp(12));
            code=field("8 位配对码");
            code.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_VARIATION_PASSWORD);
            root.addView(code);
            root.addView(new Space(this),1,dp(20));
            send=button("配对并聊天",v->request(false));
            root.addView(send);
            return;
        }
        header.addView(button("换电脑",v->{
            prefs.edit().remove("token").apply();
            pending="";
            show(false);
        }));
        LinearLayout tools=new LinearLayout(this);
        session=button("选择会话",v->chooseChat());
        session.setSingleLine();
        session.setEllipsize(android.text.TextUtils.TruncateAt.END);
        tools.addView(session,new LinearLayout.LayoutParams(0,-2,1));
        voice=new CheckBox(this);
        voice.setText("语音");
        voice.setChecked(prefs.getBoolean("voice",false));
        voice.setOnCheckedChangeListener((v,on)->prefs.edit().putBoolean("voice",on).apply());
        tools.addView(voice);
        stopAudio=button("停止",v->stopPlayback());
        stopAudio.setEnabled(false);
        tools.addView(stopAudio);
        root.addView(tools);
        scroll=new ScrollView(this);
        feed=column();
        scroll.addView(feed);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout bottom=new LinearLayout(this);
        bottom.setGravity(Gravity.CENTER_VERTICAL);
        input=field("想聊点什么？");
        input.setMaxLines(4);
        bottom.addView(input,new LinearLayout.LayoutParams(0,-2,1));
        bottom.addView(new Space(this),dp(8),1);
        send=button("发送",v->request(true));
        bottom.addView(send);
        root.addView(bottom);
        if(active)request(false);
    }

    JSONObject post(String ip,JSONObject data)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL("http://"+ip+":38621/chat").openConnection();
        c.setInstanceFollowRedirects(false);
        c.setRequestMethod("POST");
        c.setConnectTimeout(4500);
        c.setReadTimeout(9000);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type","application/json");
        try{
            try(OutputStream out=c.getOutputStream()){out.write(data.toString().getBytes("UTF-8"));}
            try(BufferedReader in=new BufferedReader(new InputStreamReader(c.getInputStream(),"UTF-8"))){
                return new JSONObject(in.readLine());
            }
        }finally{c.disconnect();}
    }
    void request(boolean sending){
        if(waiting){
            if(sending && send.isEnabled()){
                send.setEnabled(false);
                int current=generation;
                handler.postDelayed(new Runnable(){
                    public void run(){
                        if(current!=generation || !active)return;
                        if(waiting){handler.postDelayed(this,100);return;}
                        send.setEnabled(true);
                        request(true);
                    }
                },100);
            }
            return;
        }
        String ip=chat?prefs.getString("host",""):host.getText().toString().trim();
        if(!ip.matches("100\\.[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}")){
            status.setText("请填写 Tailscale IPv4 地址");return;
        }
        String[] parts=ip.split("\\.");
        int subnet=Integer.parseInt(parts[1]);
        if(subnet<64||subnet>127||Integer.parseInt(parts[2])>255||Integer.parseInt(parts[3])>255){
            status.setText("请核对地址");return;
        }
        String message=sending?input.getText().toString().trim():"";
        JSONObject body=new JSONObject();
        try{
            if(chat)body.put("token",prefs.getString("token",""));
            else body.put("code",code.getText().toString().trim());
            if(chat){
                if(cid>0)body.put("cid",cid);
                body.put("limit",limit);
                if(listenId!=0 && !sending)body.put("listen",listenId);
            }
            if(sending){
                if(cid==0 || message.isEmpty())return;
                if(!pending.equals(message)){
                    pending=message;
                    requestId=UUID.randomUUID().toString();
                }
                body.put("text",message).put("id",requestId);
            }
        }catch(JSONException error){return;}
        waiting=true;
        if(sending||!chat)send.setEnabled(false);
        int version=generation;
        network.execute(()->{
            try{
                JSONObject reply=post(ip,body);
                handler.post(()->{
                    if(version!=generation)return;
                    waiting=false;
                    send.setEnabled(true);
                    if(reply.has("error")){
                        String error=reply.optString("error");
                        if(error.startsWith("会话已删除")){cid=latest=0;last="";feed.removeAllViews();stopPlayback();}
                        if(error.contains("重新配对")){prefs.edit().remove("token").apply();show(false);}
                        status.setText(error);
                        return;
                    }
                    if(body.has("listen") && body.optInt("listen")==listenId)listenId=0;
                    if(!chat){
                        prefs.edit().putString("host",ip).putString("token",reply.optString("token")).apply();
                        show(true);
                        return;
                    }
                    if(sending){
                        if(input.getText().toString().trim().equals(message))input.setText("");
                        pending="";
                    }
                    status.setText(reply.optBoolean("busy")?"正在回复…":"已连接  ·  手机同步");
                    title.setText(reply.optString("name"));
                    sync(reply);
                });
            }catch(Exception failure){
                handler.post(()->{
                    if(version!=generation)return;
                    waiting=false;
                    send.setEnabled(true);
                    status.setText("连接失败，请检查电脑和 Tailscale");
                });
            }
        });
    }
    void draw(JSONArray rows){
        if(rows==null||last.equals(rows.toString()))return;
        boolean follow=last.isEmpty()||!scroll.canScrollVertically(1);
        last=rows.toString();
        feed.removeAllViews();
        if(rows.length()>=limit && limit<500){
            feed.addView(button("查看更早的消息",v->{limit=Math.min(500,limit+80);request(false);}));
        }
        for(int i=0;i<rows.length();i++){
            JSONObject m=rows.optJSONObject(i);
            boolean me="user".equals(m.optString("role"));
            String kind=m.optString("kind");
            String prefix=("系统错误".equals(kind)||"离线规则".equals(kind))?kind+" · ":"";
            TextView bubble=label(prefix+m.optString("content"),16,me?-1:ink);
            bubble.setTextIsSelectable(true);
            bubble.setMaxWidth((int)(getResources().getDisplayMetrics().widthPixels*.78));
            bubble.setBackground(shape(me?blue:-1));
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,-2);
            lp.gravity=me?Gravity.RIGHT:Gravity.LEFT;
            lp.setMargins(0,dp(6),0,dp(6));
            feed.addView(bubble,lp);
            if(m.optBoolean("audio") || m.optBoolean("speak")){
                TextView play=label(m.optBoolean("audio")?"▶  播放音频":"▶  语音朗读",14,blue);
                play.setOnClickListener(v->listen(m.optInt("id"),m.optBoolean("audio")));
                feed.addView(play);
            }
        }
        if(follow)scroll.post(()->scroll.fullScroll(View.FOCUS_DOWN));
    }
    final Runnable tick=new Runnable(){
        public void run(){
            if(!active)return;
            if(chat)request(false);
            handler.postDelayed(this,1800);
        }
    };
    public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().setStatusBarColor(blue);
        prefs=getSharedPreferences("link",MODE_PRIVATE);
        show(prefs.contains("token"));
    }
    public void onResume(){super.onResume();active=true;if(!waiting)send.setEnabled(true);tick.run();}
    public void onPause(){active=false;handler.removeCallbacks(tick);super.onPause();}
    public void onDestroy(){generation++;stopPlayback();mediaNetwork.shutdownNow();network.shutdownNow();super.onDestroy();}
}
