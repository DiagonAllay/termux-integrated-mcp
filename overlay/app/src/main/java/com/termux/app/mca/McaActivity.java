package com.termux.app.mca;

import android.app.*;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.os.*;
import android.view.Window;
import android.view.WindowManager;
import android.widget.*;
import org.json.JSONObject;

public final class McaActivity extends Activity {
    private static final int BACKGROUND=0xff121820, TEXT=0xffeef2f7, MUTED=0xffaab9cc;
    private static final int[][] BUTTON_STATES={{android.R.attr.state_enabled},{}};
    private final Handler handler=new Handler(Looper.getMainLooper());
    private LinearLayout body;
    private TextView summary,details,fullStatus;
    private Button arm,disarm,pair,stop,start,setup,refresh,credentials;
    private AlertDialog credentialDialog;
    private final Runnable tick=new Runnable(){public void run(){render();handler.postDelayed(this,1500);}};
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        // This screen contains no credentials, so Android screenshots are allowed.
        if(Build.VERSION.SDK_INT>=29)getWindow().getDecorView().setForceDarkAllowed(false);
        getWindow().setStatusBarColor(BACKGROUND);getWindow().setNavigationBarColor(BACKGROUND);
        getWindow().getDecorView().setSystemUiVisibility(0);
        ScrollView scroll=new ScrollView(this);scroll.setBackgroundColor(BACKGROUND);
        body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setBackgroundColor(BACKGROUND);
        int pad=(int)(20*getResources().getDisplayMetrics().density);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(BACKGROUND);
        LinearLayout header=new LinearLayout(this);header.setOrientation(LinearLayout.VERTICAL);header.setBackgroundColor(0xff213243);header.setPadding(pad,4,pad,4);
        summary=add(header,"Stopped",16);summary.setMaxLines(4);summary.setEllipsize(android.text.TextUtils.TruncateAt.END);
        details=add(header,"",14);details.setMaxLines(3);details.setEllipsize(android.text.TextUtils.TruncateAt.END);
        root.addView(header);body.setPadding(pad,pad,pad,pad);scroll.addView(body);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
        add("Termux MCA · "+McaConfiguration.VERSION+" · Temporary tunnel",24);
        button("Configuration dashboard",()->{startActivity(new Intent(this,McaDashboardActivity.class));finish();});
        button("Cloud gateway pairing",()->startActivity(new Intent(this,McaPairingActivity.class)));
        add("Temporary tunnel controls",18);
        setup=button("Install / update required packages",()->new AlertDialog.Builder(this)
            .setTitle("Install Termux packages?")
            .setMessage("Uses the configured Termux package repositories to install Python and cloudflared. After setup, a temporary authenticated HTTPS tunnel will start. No model API key is used.")
            .setPositiveButton("Install and start",(d,w)->send("setup")).setNegativeButton("Cancel",null).show());
        start=button("Start remote MCP",()->send("start"));
        stop=button("Stop & disarm",()->send("stop"));
        refresh=button("Refresh status",()->send("status"));
        add("Connection",20);
        fullStatus=add("",14);
        credentials=button("Show private connection details",this::showCredentials);
        pair=button("Generate new pairing code",()->send("pair"));
        arm=button("Arm locally",()->new AlertDialog.Builder(this)
            .setTitle("Allow bounded device actions?")
            .setMessage("Only the paired MCP client can request tools. Arbitrary command requests remain queued for local terminal review.")
            .setPositiveButton("Arm",(d,w)->send("arm")).setNegativeButton("Cancel",null).show());
        disarm=button("Disarm",()->send("disarm"));
        add("First setup: register the HTTPS MCP URL in ChatGPT's supported plugin setup on the web. Use the private connection details and pairing code. The development tunnel URL changes when restarted. Keep credentials private; no model API key is needed.",15);
        add("Local command review (in Termux):\nMCA_STATE_DIR=\"$HOME/.mca-integrated-v4\" python \"$HOME/../mca-integrated-v4/mca_full.py\" pending\n\nTo approve, replace pending with approve REQUEST_ID after inspecting the exact request.",14);
        button("Return to terminal",()->finish());
        render();
    }
    private TextView add(String text,int sp){return add(body,text,sp);}
    private TextView add(LinearLayout parent,String text,int sp){TextView t=new TextView(this);t.setText(text);t.setTextSize(sp);t.setTextColor(TEXT);t.setPadding(0,10,0,10);parent.addView(t);return t;}
    private Button button(String text,Runnable task){Button b=new Button(this);b.setText(text);b.setAllCaps(false);b.setTextColor(new ColorStateList(BUTTON_STATES,new int[]{0xffeff7ff,MUTED}));b.setBackgroundTintList(new ColorStateList(BUTTON_STATES,new int[]{0xff27506a,0xff24303d}));b.setOnClickListener(v->task.run());body.addView(b);return b;}
    private void send(String action){
        Intent i=new Intent(this,McaService.class).setAction(action);
        if(("start".equals(action)||"setup".equals(action))&&Build.VERSION.SDK_INT>=26)startForegroundService(i);
        else startService(i);
        if("start".equals(action)||"setup".equals(action)){start.setEnabled(false);setup.setEnabled(false);}
    }
    private void copyPrivate(String value){
        if(value.isEmpty())return;
        ClipboardManager clipboard=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
        if(clipboard==null)return;
        ClipData clip=ClipData.newPlainText("MCP connection detail",value);
        PersistableBundle extras=new PersistableBundle();
        extras.putBoolean("android.content.extra.IS_SENSITIVE",true);
        clip.getDescription().setExtras(extras);
        clipboard.setPrimaryClip(clip);
        Toast.makeText(this,"Copied private detail",Toast.LENGTH_SHORT).show();
    }
    private void privateRow(LinearLayout layout,String label,String value){
        TextView t=new TextView(this);t.setText(label+"\n"+(value.isEmpty()?"Used or expired":value));t.setTextSize(15);t.setTextColor(0xff111827);t.setPadding(0,10,0,4);
        t.setTextIsSelectable(true);t.setSaveEnabled(false);layout.addView(t);
        Button b=new Button(this);b.setText("Copy "+label);b.setAllCaps(false);b.setEnabled(!value.isEmpty());
        b.setOnClickListener(v->copyPrivate(value));layout.addView(b);
    }
    private void showCredentials(){
        try {
            JSONObject data=new JSONObject(McaService.state);
            if(!"ready".equals(data.optString("status")))return;
            if(credentialDialog!=null)credentialDialog.dismiss();
            ScrollView scroll=new ScrollView(this);
            LinearLayout content=new LinearLayout(this);content.setOrientation(LinearLayout.VERTICAL);content.setBackgroundColor(0xfffafafa);
            int pad=(int)(16*getResources().getDisplayMetrics().density);content.setPadding(pad,0,pad,pad);
            scroll.addView(content);
            privateRow(content,"MCP URL",data.optString("mcp_url"));
            privateRow(content,"OAuth client ID",data.optString("client_id"));
            privateRow(content,"OAuth client secret",data.optString("client_secret"));
            privateRow(content,"Pairing code",data.optString("pairing_code"));
            AlertDialog d=new AlertDialog.Builder(this,android.R.style.Theme_Material_Light_Dialog_Alert).setTitle("Private connection details")
                .setView(scroll).setPositiveButton("Close",null).create();
            Window w=d.getWindow();
            if(w==null)return;
            // Fail closed: never show secrets in a window lacking screenshot protection.
            w.addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            credentialDialog=d;
            d.setOnDismissListener(x->{if(credentialDialog==d)credentialDialog=null;});
            d.show();
        }catch(Exception ignored){}
    }
    private void render(){
        try {
            JSONObject data=new JSONObject(McaService.state);
            String s=data.optString("status","stopped");
            boolean ready="ready".equals(s);
            boolean active=ready||"connecting".equals(s)||"starting".equals(s)||"installing".equals(s);
            summary.setTextColor(ready?0xff6ee7b7:active?0xfffcd34d:("stopped".equals(s)||"closed".equals(s))?TEXT:0xfffda4af);
            summary.setText((ready?"Public HTTPS verified · "+data.optInt("tools")+" tools":s.replace('_',' '))+"\n"+data.optString("message","")+(ready?"\nAuthenticated initialization: "+data.optInt("mcp_initialize_count")+" · discovery: "+data.optInt("mcp_tools_list_count")+" · safe tool calls: "+data.optInt("mcp_safe_probe_count"):""));
            fullStatus.setText(summary.getText());
            if(ready){
                details.setText((data.optBoolean("armed")?"Armed · "+data.optInt("seconds_remaining")+" seconds remaining":"Disarmed")
                    +"\n"+(data.optInt("authenticated_tokens")>0?"Authenticated token issued":"Awaiting OAuth pairing")
                    +"\nPairing code: "+(data.optInt("pair_expires_in")>0?"available":"used or expired"));
            }else{
                details.setText("No active endpoint.");
                if(credentialDialog!=null)credentialDialog.dismiss();
            }
            start.setEnabled(!active);setup.setEnabled(!active);stop.setEnabled(active);
            arm.setText("Arm for "+data.optInt("arm_minutes",new McaSettings(this).number("arm"))+" minute(s)");arm.setEnabled(ready);disarm.setText("Arm for "+data.optInt("arm_minutes",new McaSettings(this).number("arm"))+" minute(s)");arm.setEnabled(ready);pair.setEnabled(ready);refresh.setEnabled(ready);credentials.setEnabled(ready);
        }catch(Exception ignored){}
    }
    @Override protected void onResume(){super.onResume();handler.post(tick);}
    @Override protected void onPause(){
        handler.removeCallbacks(tick);
        if(credentialDialog!=null)credentialDialog.dismiss();
        super.onPause();
    }
}
