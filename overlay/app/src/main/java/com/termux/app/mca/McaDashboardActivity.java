package com.termux.app.mca;

import android.app.*;
import android.content.*;
import android.graphics.Typeface;
import android.os.*;
import android.provider.Settings;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;

/** Local dashboard. Cloud proof and temporary tunnel remain separate. */
public final class McaDashboardActivity extends Activity {
    private static final int BG=0xff101721,FG=0xffeef4fa,MUTED=0xffaebdce,ACCENT=0xff77dfba, PANEL=0xff213243;
    private static final ExecutorService QUEUE=Executors.newSingleThreadExecutor();
    private static final int EXPORT=4601,IMPORT=4602;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private McaSettings config;
    private final McaConfiguration knowledge=new McaConfiguration(McaSettings.TOOLS,McaSettings.WRITE,McaAndroidService.TOOLS);
    private int topicIndex=1,goalIndex;
    private final Map<String,TextView> knowledgeStatus=new LinkedHashMap<>();
    private TextView knowledgeSummary;
    private String renderedAuth="";
    private final Map<String,Observation> observations=new HashMap<>();
    private static final long OBSERVATION_MS=90000L;
    private static final class Observation {
        final long time=SystemClock.elapsedRealtime();
        final boolean ok,active;
        final int seconds,policy,version;
        final String error,state;
        Observation(JSONObject j){
            ok=j.optBoolean("ok");active=j.optBoolean("active");seconds=j.optInt("seconds",0);
            JSONObject settings=j.optJSONObject("settings");
            policy=settings==null?-1:settings.optInt("probe_enabled",-1);
            version=j.optInt("version",-1);error=McaLogs.safe(j.optString("error"));
            state=j.optString("state");
        }
    }
    private LinearLayout body;
    private ScrollView scroll;
    private TextView live,operation;
    private LinearLayout neededControls;
    private List<String> lastRoutes;
    private String guideOutcome="",queueState="";
    private String page="home";
    private JSONObject profile,managed,keyState,cloudState;
    private boolean busy,active;
    private String nativePackage="";
    private boolean nativeReadOnly=true;
    private boolean sessionNative=false;
    private boolean sessionDirect=false;
    private String sessionAuth="";
    private TextView accessibilityState;
    private LinearLayout commandList;
    
    private boolean commandRefreshBusy;
    private long nextCommandRefresh;
    private int generation;
    private AlertDialog privateDialog;
    private final Runnable tick=new Runnable(){public void run(){if(!active)return;updateLive();updateKnowledge();if("commands".equals(page)&&SystemClock.elapsedRealtime()>=nextCommandRefresh)refreshCommands();ui.postDelayed(this,1500);}};
    @Override public void onCreate(Bundle s){
        super.onCreate(s);
        config=new McaSettings(this);
        // Ordinary configuration pages are screenshot-safe. Secret input uses separate secure dialogs.
        if(Build.VERSION.SDK_INT>=29)getWindow().getDecorView().setForceDarkAllowed(false);
        getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        scroll=new ScrollView(this);scroll.setBackgroundColor(BG);
        body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setPadding(dp(18),dp(12),dp(18),dp(24));
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(BG);
        LinearLayout header=new LinearLayout(this);header.setOrientation(LinearLayout.VERTICAL);header.setBackgroundColor(PANEL);header.setPadding(dp(18),dp(3),dp(18),dp(3));
        text(header,"Page status",12,MUTED);
        live=text(header,"",14,ACCENT);live.setMaxLines(5);live.setEllipsize(android.text.TextUtils.TruncateAt.END);
        operation=text(header,"",13,MUTED);operation.setMaxLines(2);operation.setEllipsize(android.text.TextUtils.TruncateAt.END);operation.setVisibility(View.GONE);
        root.addView(header);
        scroll.addView(body);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);show("home");
    }
    private int dp(int n){return (int)(n*getResources().getDisplayMetrics().density);}
    private TextView text(String value,int size,int color){return text(body,value,size,color);}
    private TextView text(LinearLayout parent,String value,int size,int color){
        TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(color);t.setPadding(0,dp(6),0,dp(7));parent.addView(t);return t;
    }
    private void note(String msg){text(msg,14,MUTED);}
    private void title(String msg){TextView t=text(msg,24,FG);t.setTypeface(null,Typeface.BOLD);}
    private Button button(String name,Runnable fn){return button(body,name,fn);}
    private Button button(LinearLayout parent,String name,Runnable fn){
        Button b=new Button(this);b.setText(name);b.setAllCaps(false);b.setTextColor(FG);b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(PANEL));b.setMinHeight(dp(48));b.setOnClickListener(v->fn.run());parent.addView(b);return b;
    }
    private void row(String name,String desc,String target){button(name,()->show(target));note(desc);}
    private void field(String label,String value){text(label,13,MUTED);text(value,16,FG);}
    private void opt(String name,String key,boolean enabled){
        Switch sw=new Switch(this);sw.setPadding(0,dp(8),0,dp(8));sw.setText(name);sw.setTextColor(FG);sw.setChecked(config.bool(key));sw.setEnabled(enabled);body.addView(sw);
        sw.setOnCheckedChangeListener((v,checked)->{
            if(("boot".equals(key)||"background_renew".equals(key))&&checked){
                new AlertDialog.Builder(this).setTitle(name).setMessage("Only the harmless proof listener is affected. No automatic arming, command approval or unrestricted device access.")
                    .setPositiveButton("Enable",(d,w)->config.p.edit().putBoolean(key,true).apply())
                    .setNegativeButton("Cancel",(d,w)->sw.setChecked(false)).setOnCancelListener(d->sw.setChecked(false)).show();
            }else config.p.edit().putBoolean(key,checked).apply();
            if("advanced".equals(key)){show(page);}
        });
    }
    private Spinner selector(String label,String[] names,int selected){
        text(label,15,FG);Spinner sp=new Spinner(this);ArrayAdapter<String> adapter=new ArrayAdapter<String>(this,android.R.layout.simple_spinner_item,names){
            @Override public View getView(int pos,View convert,android.view.ViewGroup parent){View v=super.getView(pos,convert,parent);if(v instanceof TextView)((TextView)v).setTextColor(FG);return v;}
        };
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);sp.setAdapter(adapter);sp.setSelection(Math.max(0,selected),false);
        sp.setBackgroundTintList(android.content.res.ColorStateList.valueOf(ACCENT));body.addView(sp);return sp;
    }
    private void numbers(String label,String key,String unit,boolean enabled){
        int[] values=McaSettings.INTS.get(key);String[] labels=new String[values.length];int selected=0;
        for(int i=0;i<values.length;i++){labels[i]=values[i]+" "+unit;if(values[i]==config.number(key))selected=i;}
        Spinner sp=selector(label,labels,selected);sp.setEnabled(enabled);
        sp.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> p){}public void onItemSelected(AdapterView<?> p,View v,int i,long id){if(enabled)config.p.edit().putInt(key,values[i]).apply();}});
    }
    private boolean tunnelActive(){
        try{String s=new JSONObject(McaService.state).optString("status");return Arrays.asList("ready","connecting","starting","installing","setup").contains(s);}catch(Exception e){return true;}
    }
    private String checked(String key,String success){
        Observation o=recent(key);
        return o==null?"Not recently checked":o.ok?success:"Not verified · "+o.error;
    }
    private String keySummary(){
        Observation k=recent("key");
        if(k==null||!k.ok)return checked("key","Verified");
        long seconds=Math.max(0,k.seconds-(SystemClock.elapsedRealtime()-k.time)/1000L);
        return k.active&&seconds>0?"Active at check · up to "+((seconds+3599)/3600)+" h remaining":"Inactive or expired";
    }
    private void updateLive(){
        if(accessibilityState!=null)accessibilityState.setText(McaAndroidService.connected()?"Connected":"Not enabled");
        if(live==null)return;
        String tunnel="Stopped";
        try{JSONObject s=new JSONObject(McaService.state);tunnel=s.optString("status","stopped")+" · "+s.optInt("tools",0)+" listed tools";}catch(Exception ignored){}
        McaProofService.SessionView confirmed=McaProofService.confirmedSession();
        String common="Network: "+config.networkLabel(this)+" · Cloud: "+(confirmed!=null?("key".equals(confirmed.auth)?"API key":"OAuth")+" · "+confirmed.seconds+"s · "+(confirmed.direct?"DIRECT":"manual"):McaProofService.cloudActive?"Starting / stopping · not confirmed":"Disarmed");
        String detail;
        switch(page){
            case "connect":case "gateway":detail="Profile: "+checked("profile","Read")+"\nRelay: "+checked("gateway","Supported at check");break;
            case "apikey":detail="API key: "+keySummary();break;
            case "oauth":detail="OAuth: "+checked("oauth","Gateway checked; client unverified");break;
            case "session":detail="Android: "+(McaAndroidService.connected()?"Accessibility connected":"Accessibility off")+" · "+(confirmed!=null?(confirmed.nativeScoped?"Included in lease":"Not included"):(sessionNative?"Selected for next session":"Not selected"));break;
            case "tools":detail=(config.allowedTools().isEmpty()?0:config.allowedTools().split(",").length)+" tools selected for next session"+(config.bool("readonly")?" · read-only":"");break;
            case "policy":Observation p=recent("policy");detail="Gateway policy: "+checked("policy",p!=null&&p.policy==1?"Enabled at check":p!=null&&p.policy==0?"Disabled at check":"Unverified");break;
            case "commands":detail=queueState.isEmpty()?"Reading local queue…":queueState;break;
            case "guide":case "knowledge":detail=guideOutcome;break;
            case "network":detail="Policy: "+config.network()+" · "+(config.eligible(this)?"Eligible":"Not eligible");break;
            case "backup":detail="Local preferences only · credentials excluded";break;
            case "settings":detail="Changes to tool selection apply to next session";break;
            case "diag":detail="Policy: "+checked("policy","Read at check")+" · Proof: "+McaProofService.acknowledgements+" acknowledged";break;
            default:detail="Proof: "+McaProofService.status+" · "+McaProofService.acknowledgements+" acknowledged\nTunnel: "+tunnel;break;
        }
        live.setText(common+(detail.isEmpty()?"":"\n"+detail));
    }
    private void confirmCloudArm(String auth,boolean nativeMode){
        if(McaProofService.running||McaProofService.cloudActive||tunnelActive()){
            toast("Stop proof listener and temporary tunnel first");return;
        }
        String tools=config.allowedTools();
        if(!nativeMode&&(tools.isEmpty()||"mobile_ping".equals(tools))){toast("Enable at least one extended tool first");return;}
        final boolean direct=sessionDirect;
        if(direct&&(config.bool("readonly")||!Arrays.asList(tools.split(",")).containsAll(Arrays.asList("termux_request_command","termux_command_result")))){
            toast("Enable both command tools and disable global read-only first");return;
        }
        final String chosenScope=nativeMode?nativePackage:"";
        final boolean chosenReadOnly=nativeReadOnly||config.bool("readonly");
        if(nativeMode&&(!McaAndroidService.connected()||!McaAndroidService.validScope(this,chosenScope))){toast("Enable Android accessibility and choose an app scope first");return;}
        String nativeSummary=nativeMode?"\n\nNative scope: "+McaAndroidService.scopeLabel(chosenScope)+"\nRead-only: "+chosenReadOnly+"\nAll screen reads, screenshots and UI actions need your approval on the phone. Secure screens are unavailable.":"";
        String commandSummary=direct?
            "DIRECT COMMANDS: Trusted clients may execute arbitrary commands without asking again during this session. Commands run with the full Termux app account permissions, including private files and credentials. They are NOT sandboxed. Commands can change or delete data, make network requests and launch other processes. Stop/expiry stops managed commands, not effects already performed or processes that escape supervision. Android still enforces its own permissions.":
            "Manual-mode commands require separate local keyboard approval and run with Termux permissions.";
        new AlertDialog.Builder(this).setTitle((direct?"Arm DIRECT commands for ":"Arm cloud tools for ")+config.number("arm")+" minutes?")
            .setMessage("Authentication: "+auth+". Only trusted connected clients using this mode can request these tools while armed. File data and results pass through Cloudflare. "+commandSummary+"\n\n"+tools.replace(",",", ")+nativeSummary)
            .setPositiveButton(direct?"Arm direct commands":"Arm locally",(d,w)->{
                McaProofService.startCloud(this,auth,chosenScope,chosenReadOnly,direct);
                sessionDirect=false;updateLive();
            }).setNegativeButton("Cancel",null).show();
    }
    private String parentPage(String target){
        if(Arrays.asList("apikey","oauth","gateway").contains(target))return "connect";
        if(Arrays.asList("connect","tools","service","network","policy","backup","knowledge").contains(target))return "settings";
        return "home";
    }
    private void confirmExtend(){
        McaProofService target=McaProofService.extensionTarget();
        if(target==null){toast("Arm an active cloud session first");return;}
        new AlertDialog.Builder(this).setTitle("Extend active session?")
            .setMessage("Refresh the current local authorization to five minutes from now. Authentication, app scope, tool permissions and command mode are unchanged. If direct mode is active, commands remain pre-authorized. You can repeat this locally; no automatic renewal.")
            .setPositiveButton("Extend locally",(d,w)->{if(McaProofService.requestExtension(target))toast("Extension requested; check live status");else toast("Session ended or extension already requested");})
            .setNegativeButton("Cancel",null).show();
    }
    private void stopAll(){
        McaAndroidService.disarm();McaProofService.stop(this);
        if(tunnelActive())try{startService(new Intent(this,McaService.class).setAction("stop"));}catch(Exception ignored){toast("Check temporary tunnel stop status");}
        // Reduce accidental reuse; repeated arming still requires an explicit local confirmation.
        sessionAuth="";sessionNative=false;sessionDirect=false;nativePackage="";nativeReadOnly=true;
        show(page);
    }
    private void chooseNativeApp(){
        if(McaProofService.running||McaProofService.cloudActive||tunnelActive()){toast("Stop sessions first");return;}
        List<android.content.pm.ResolveInfo> apps=getPackageManager().queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),0);
        TreeMap<String,String> choices=new TreeMap<>();
        for(android.content.pm.ResolveInfo app:apps){String pkg=app.activityInfo.packageName;if(McaAndroidService.validPackage(this,pkg))choices.put(app.loadLabel(getPackageManager())+" · "+pkg,pkg);}
        String[] names=choices.keySet().toArray(new String[0]);
        if(names.length==0){toast("No supported user-installed launcher apps");return;}
        new AlertDialog.Builder(this).setTitle("Select one app").setItems(names,(d,w)->{nativePackage=choices.get(names[w]);show("session");}).setNegativeButton("Cancel",null).show();
    }
    private void openNativeApp(){
        try{Intent launch=getPackageManager().getLaunchIntentForPackage(nativePackage);if(launch!=null&&McaAndroidService.validPackage(this,nativePackage))startActivity(launch);else toast("Choose an app first");}catch(Exception e){toast("App launch unavailable");}
    }
    private void show(String target){
        generation++;page=target;knowledgeStatus.clear();knowledgeSummary=null;neededControls=null;lastRoutes=null;guideOutcome="";queueState="";body.removeAllViews();scroll.scrollTo(0,0);accessibilityState=null;commandList=null;
        if(!"home".equals(target))button("‹ "+("connect".equals(parentPage(target))?"Connection":"settings".equals(parentPage(target))?"Settings":"Dashboard"),()->show(parentPage(target)));
        switch(target){
            case "home":
                title("Termux MCA · "+McaConfiguration.VERSION);note("Screenshots allowed on normal pages; credential dialogs remain private.");
                
                row("Start an authorized session","Select API key or OAuth, access scope and duration","session");
                button("Extend active session",this::confirmExtend);
                Button stop=button("Stop & disarm all sessions",this::stopAll);
                stop.setBackgroundTintList(android.content.res.ColorStateList.valueOf(0xff71383b));
                row("Configuration guide","Choose an objective and check its dependencies","guide");
                row("Diagnostics","Redacted gateway and device status","diag");
                row("Local command approval","Show pending cloud commands and review locally","commands");
                row("Configuration","Connection, permissions, security and maintenance","settings");
                button("Return to Termux terminal",this::finish);
                break;
            case "connect":
                title("Connection setup");
                note("Both authentication methods use the same existing Worker and D1. Discovery does not arm the phone.");
                row("API key authentication","Recommended for simple setup · /mcp-key","apikey");
                row("OAuth & pairing","One-time code and OAuth credentials · /mcp","oauth");
                row("Gateway & connection profile","Worker, D1, support check and maintenance","gateway");
                note("The gateway support check does not prove discovery by the connected ChatGPT client. Use Gateway & profile for maintenance.");
                break;
            case "settings":
                title("Configuration");
                row("Configuration guide","Readiness and missing requirements by objective","guide");
                row("All settings and relationships","Browse the unified configuration knowledge by topic","knowledge");
                row("Connection setup","Gateway, authentication and pairing","connect");
                row("Tools & permissions","Configure allowed tools and read-only restrictions","tools");
                row("Connection & service","Proof listener, background preferences, temporary tunnel","service");
                row("Network","Network policy and retry settings","network");
                row("Security & gateway policy","Server lifetimes, access revocation and proof permission","policy");
                row("Backup & maintenance","Non-secret local settings and recovery","backup");
                opt("Advanced settings","advanced",true);
                break;
            case "gateway":
                title("Gateway & profile");
                if(profile==null){note("Read your existing private proof profile. Credentials are not displayed.");}
                else if(profile.optBoolean("ok")){
                    field("Configured MCP endpoint",profile.optString("mcp_url"));button("Copy endpoint",()->copy(profile.optString("mcp_url")));
                    field("Worker",profile.optString("worker"));field("D1 name (expected)",profile.optString("database"));
                    note("Worker and database identity are checked during authenticated upgrade. A local filename is not proof of live connection.");
                }else note("Profile: "+McaLogs.safe(profile.optString("error")));
                button("Read configured profile",()->request("local",null,r->{profile=r;show("gateway");}));
                button("Check cloud tool support",()->request("cloud_status",null,r->{cloudState=r;show("gateway");}));
                if(cloudState!=null)note(cloudState.optBoolean("ok")?"Extended relay v3 verified at last check":"Not verified · "+McaLogs.safe(cloudState.optString("error")));
                text("Cloudflare account ID",15,FG);
                EditText account=new EditText(this);account.setTextColor(FG);account.setHintTextColor(MUTED);account.setHint("32 hexadecimal characters");account.setSingleLine(true);account.setSaveEnabled(false);account.setText(config.account());body.addView(account);
                button("Save account ID",()->{String s=account.getText().toString().trim();if(s.isEmpty()||s.matches("[0-9A-Fa-f]{32}")){config.p.edit().putString("account",s).apply();toast("Saved locally");}else toast("Invalid account ID");});
                button("Verify / upgrade existing gateway",()->startActivity(new Intent(this,McaPairingActivity.class)));
                if(profile==null||!profile.optBoolean("ok")){
                    note("Lost local profile after reinstall? Recover using Cloudflare owner access. Existing API-key record and endpoint are retained. Old OAuth grants and remote sessions are revoked.");
                    button("Recover existing gateway",this::recoverGateway);
                }
                if(config.bool("advanced")){note("Recovery: replace the local profile only with complete credentials for an existing owner-controlled proof gateway. The helper verifies identity and pairing hash before replacement.");
                    button("Import verified gateway credentials",this::importProfile);}
                break;
            case "apikey":
                title("API key authentication");
                note("Alternative to OAuth on the same Worker and D1. Bearer authentication. The upgraded gateway advertises 30 tools. ChatGPT must discover the full catalog; additional tools require a separate local arm to execute. OAuth and temporary tunnel are preserved.");
                if(keyState!=null&&keyState.optBoolean("ok")){
                    field("MCP server URL",keyState.optString("api_key_url"));button("Copy API key endpoint",()->copy(keyState.optString("api_key_url")));
                    Spinner duration=selector("New key validity",new String[]{"7 days","30 days","90 days"},1);
                    int revision=keyState.optInt("revision",-1);
                    button("Generate / rotate API key",()->new AlertDialog.Builder(this).setTitle("Generate a new proof access key?")
                        .setMessage("Replaces the previous API key immediately. The new key is shown once in a protected dialog. Existing OAuth sessions are not affected.")
                        .setPositiveButton("Generate",(d,w)->{try{request("key_rotate",new JSONObject().put("revision",revision).put("days",new int[]{7,30,90}[duration.getSelectedItemPosition()]),this::onKeyResult);}catch(Exception ignored){toast("Invalid settings");}}).setNegativeButton("Cancel",null).show());
                    button("Revoke API key",()->new AlertDialog.Builder(this).setTitle("Revoke proof access key?")
                        .setMessage("Stops new API-key requests. Already claimed work may finish; new extended requests are denied. OAuth sessions are not affected.")
                        .setPositiveButton("Revoke",(d,w)->{try{request("key_revoke",new JSONObject().put("revision",revision).put("confirm","REVOKE"),this::onKeyResult);}catch(Exception ignored){}}).setNegativeButton("Cancel",null).show());
                }else if(keyState!=null)note("Not verified · "+McaLogs.safe(keyState.optString("error")));
                button("Check API key status",()->request("key_status",null,this::onKeyResult));
                row("Gateway maintenance","Check support or upgrade the existing Worker","gateway");
                note("In ChatGPT, choose Server URL, API key and Bearer if offered. Paste the generated key into the credential field, never the URL. If lost or a request times out, check status and generate a replacement.");
                break;
            case "session":
                title("Authorized session");
                note("Choose the authentication method used by the connected ChatGPT plugin. No access is granted until you confirm the local arm.");
                boolean canConfigure=!McaProofService.running&&!McaProofService.cloudActive&&!tunnelActive();
                Spinner auth=selector("Authentication",new String[]{"Choose method","API key","OAuth"},
                    "key".equals(sessionAuth)?1:"oauth".equals(sessionAuth)?2:0);
                auth.setEnabled(canConfigure);
                auth.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
                    public void onNothingSelected(AdapterView<?> p){}
                    public void onItemSelected(AdapterView<?> p,View v,int i,long id){
                        if(canConfigure)sessionAuth=i==1?"key":i==2?"oauth":"";
                    }
                });
                numbers("Local arm duration","arm","min",canConfigure);
                int selectedCount=config.allowedTools().isEmpty()?0:config.allowedTools().split(",").length;
                field("Mobile + Termux tools",selectedCount+" / 21 selected"+(config.bool("readonly")?" · read-only":""));
                button("Tools & permissions",()->show("tools"));
                boolean canDirect=canConfigure&&!config.bool("readonly")&&Arrays.asList(config.allowedTools().split(",")).containsAll(Arrays.asList("termux_request_command","termux_command_result"));
                if(!canDirect)sessionDirect=false;
                Switch directSwitch=new Switch(this);directSwitch.setTextColor(FG);directSwitch.setText("Full direct command execution");
                directSwitch.setChecked(sessionDirect);directSwitch.setEnabled(canDirect);body.addView(directSwitch);
                directSwitch.setOnCheckedChangeListener((v,b)->{if(canDirect)sessionDirect=b;});
                note("Off: review every command locally. On: authorize commands directly for this session only. Requires both command tools and global read-only off. Full Termux permissions; not a sandbox.");
                Switch include=new Switch(this);include.setTextColor(FG);include.setText("Include Android interaction");
                include.setChecked(sessionNative);include.setEnabled(canConfigure);body.addView(include);
                include.setOnCheckedChangeListener((v,b)->{if(canConfigure){sessionNative=b;show("session");}});
                if(sessionNative){
                    note("Choose one app or all supported user-installed apps. Every screen read, screenshot and action needs local approval. Secure screens and system apps are unavailable.");
                    text("Accessibility",13,MUTED);accessibilityState=text(McaAndroidService.connected()?"Connected":"Not enabled",16,FG);
                    button("Open Android accessibility settings",()->startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
                    Switch allApps=new Switch(this);allApps.setTextColor(FG);allApps.setText("All supported apps");
                    allApps.setChecked(McaAppScope.all(nativePackage));allApps.setEnabled(canConfigure);body.addView(allApps);
                    allApps.setOnCheckedChangeListener((v,b)->{
                        if(!canConfigure||McaProofService.running||McaProofService.cloudActive||tunnelActive())return;
                        nativePackage=b?McaAppScope.ALL_APPS:"";show("session");
                    });
                    if(McaAppScope.all(nativePackage)){
                        field("App scope","Any eligible foreground user-installed app");
                        note("Switch apps on your phone during the session. Each app requires a new screen read and local approval. No protected or system windows.");
                    }else{
                        field("Selected app",nativePackage.isEmpty()?"None":nativePackage);
                        Button choose=button("Choose a supported app",this::chooseNativeApp);choose.setEnabled(canConfigure);
                        button("Open selected app locally",this::openNativeApp);
                    }
                    Switch ro=new Switch(this);ro.setTextColor(FG);ro.setText("Native read-only");
                    ro.setChecked(nativeReadOnly||config.bool("readonly"));ro.setEnabled(canConfigure&&!config.bool("readonly"));body.addView(ro);
                    ro.setOnCheckedChangeListener((v,b)->nativeReadOnly=b);
                    note("Android 14+ is required for safe window screenshots.");
                }
                Button arm=button("Arm selected session",()->{
                    int choice=auth.getSelectedItemPosition();
                    if(choice==0){toast("Choose API key or OAuth first");return;}
                    confirmCloudArm(choice==1?"key":"oauth",sessionNative);
                });
                arm.setEnabled(canConfigure);
                button("Stop & disarm all sessions",this::stopAll);
                button("Refresh session controls",()->show("session"));
                note("Cloudflare tools remain timed and locally controlled. Stop other sessions before arming. No automatic re-arm.");
                break;
            case "commands":
                title("Local command approval");
                note("Cloud API-key and OAuth requests share this local queue, separate from the temporary tunnel. Manual requests require terminal review; direct requests run only in a locally pre-authorized direct session. Commands are not sandboxed.");
                queueState="Reading local queue…";
                button("Refresh pending commands",this::refreshCommands);
                button("Extend active session",this::confirmExtend);
                commandList=new LinearLayout(this);commandList.setOrientation(LinearLayout.VERTICAL);body.addView(commandList);
                button("Copy terminal pending command",()->copy(commandCli()+" pending"));
                button("Return to Termux terminal",this::finish);
                note("Paste the copied command into your terminal. Review every argument and type the exact APPROVE confirmation yourself. No command runs from this page. Expired requests need a fresh request under a new local session.");
                nextCommandRefresh=0;refreshCommands();
                break;
            case "oauth":
                title("OAuth & pairing");button("Pairing code, countdown and private credentials",()->startActivity(new Intent(this,McaPairingActivity.class)));
                note("Manage auto-renew and the private pairing code in the pairing screen.");
                numbers("Pairing status check interval","pair_poll","sec",true);
                note("Used or locked codes require manual renewal. Background renew checks run only if the proof listener is active and enabled in Connection & service.");
                field("Client ID","mca-owner");button("Copy client ID",()->copy("mca-owner"));
                field("Scope","mca.probe");button("Copy scope",()->copy("mca.probe"));
                if(profile!=null&&profile.optBoolean("ok")){
                    field("Authorization endpoint",profile.optString("authorize"));
                    button("Copy authorization URL",()->copy(profile.optString("authorize")));
                    field("Token endpoint",profile.optString("token_url"));
                    button("Copy token URL",()->copy(profile.optString("token_url")));
                }else button("Read discovered endpoint configuration",()->request("local",null,r->{profile=r;show("oauth");}));
                field("Callback","https://chatgpt.com/connector_platform_oauth_redirect");
                button("Copy callback",()->copy("https://chatgpt.com/connector_platform_oauth_redirect"));
                field("Client authentication","client_secret_post / client_secret_basic · PKCE S256");
                note("Client identity, scope, redirect and HTTPS paths are pinned; edit only through a verified profile rather than sending credentials to an arbitrary URL.");
                button("Configure server lifetimes",()->show("policy"));
                if(config.bool("advanced"))button("Rotate OAuth client secret / recover pending rotation",this::rotateSecret);
                break;
            case "service":
                title("Connection & service");
                button("Start foreground proof listener",()->{McaProofService.start(this);updateLive();});
                button("Stop foreground proof listener",()->{McaProofService.stop(this);updateLive();});
                row("Network & retry settings","Shared network policy for proof and cloud requests","network");
                opt("Start proof listener after device boot","boot",true);
                opt("Renew expired unused codes in background","background_renew",true);
                numbers("Phone proof polling interval","proof_poll","sec",true);
                note("Only a random mobile_ping challenge can be acknowledged. A persistent notification is required. Android or the phone vendor may stop the service when background execution is restricted.");
                button("Android notification settings",()->{Intent i=new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,getPackageName());try{startActivity(i);}catch(Exception ignored){toast("Open Android app settings");}});
                button("Original temporary tunnel controls",()->startActivity(new Intent(this,McaActivity.class)));
                break;
            case "network":
                title("Network & connectivity");
                String[] networks={"any","wifi","cellular"};String[] labels={"Any eligible network","Wi-Fi only","Mobile data only"};int selected=Arrays.asList(networks).indexOf(config.network());
                Spinner n=selector("Cloud gateway requests",labels,selected);n.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> p){}public void onItemSelected(AdapterView<?> p,View v,int i,long id){config.p.edit().putString("network",networks[i]).apply();}});
                opt("Retry after network becomes available","reconnect",true);
                numbers("Retry interval","retry","sec",true);
                numbers("HTTPS request timeout","timeout","sec",true);
                note("The app checks the active Android network before each gateway helper operation. This is not a network firewall; the OS can change routes during an in-flight operation. The separate temporary tunnel retains its existing networking.");
                button("Check gateway now",()->request("inspect",null,r->{managed=r;show("diag");}));
                break;
            case "tools":
                title("Cloud and temporary tunnel permissions");
                boolean editable=!tunnelActive()&&!McaProofService.cloudActive;
                note("Settings apply to the next locally armed cloud or temporary tunnel session. Cloud ping remains governed by gateway policy. Stop active sessions before editing.");
                if(!editable)button("Stop and disarm temporary tunnel",()->startService(new Intent(this,McaService.class).setAction("stop")));
                if(McaProofService.cloudActive)button("Stop & disarm cloud tools",()->McaProofService.stop(this));
                if(!editable)button("Refresh edit availability",()->show("tools"));
                opt("Restrict armed sessions to read-only tools","readonly",editable);
                note("Local arming is required where existing tools require it. Manual command requests require separate interactive approval in Termux. Direct commands require an explicit local session authorization.");
                button("Return to authorized session",()->show("session"));
                if(config.bool("advanced")){
                    String lastGroup="";
                    for(String tool:McaSettings.TOOLS){
                        String group=McaConfiguration.group(tool);
                        if(!group.equals(lastGroup)){text(group,18,ACCENT);lastGroup=group;}
                        Switch s=new Switch(this);s.setText(tool.replace('_',' '));s.setTextColor(FG);s.setPadding(0,dp(4),0,dp(4));s.setChecked(config.tool(tool));s.setEnabled(editable);body.addView(s);
                        s.setOnCheckedChangeListener((v,b)->{if(!tunnelActive()&&!McaProofService.cloudActive)config.p.edit().putBoolean("tool_"+tool,b).apply();else{v.setEnabled(false);toast("Stop tunnel first");}});
                    }
                }else button("Show individual tools",()->{config.p.edit().putBoolean("advanced",true).apply();show("tools");});
                text("Android tools · 9",18,ACCENT);
                note("Native permissions are scoped to the local session, not persistent tool switches. Android interaction and read-only options determine their effective grant.");
                for(String tool:McaAndroidService.TOOLS)text(tool,13,MUTED);
                button("Configure Android session scope",()->show("session"));
                break;
            case "policy":
                title("Security & gateway policy");
                note("Server settings are authenticated with the existing device key. New lifetimes apply to future codes and tokens only. Existing tokens are unchanged unless explicitly revoked.");
                button("Load current server settings",()->request("policy_status",null,r->{managed=r;show("policy");}));
                if(managed!=null&&managed.optBoolean("ok")){
                    JSONObject s=managed.optJSONObject("settings");
                    if(s!=null){field("Server revision",Integer.toString(s.optInt("revision")));Map<String,Spinner> controls=new LinkedHashMap<>();
                        controls.put("pair_seconds",serverOption("New pairing code validity",new int[]{900,1800,3600,7200},s.optInt("pair_seconds"),60,"min"));
                        controls.put("access_seconds",serverOption("Access token validity",new int[]{300,900,1800},s.optInt("access_seconds"),60,"min"));
                        if(config.bool("advanced")){
                            controls.put("refresh_seconds",serverOption("Refresh token validity",new int[]{3600,21600,43200,86400},s.optInt("refresh_seconds"),3600,"hr"));
                            controls.put("code_seconds",serverOption("Authorization code validity",new int[]{90,180,300},s.optInt("code_seconds"),1,"sec"));
                        }
                        Switch permit=new Switch(this);permit.setTextColor(FG);permit.setText("Allow cloud phone proof and armed tools");permit.setChecked(s.optInt("probe_enabled")==1);body.addView(permit);
                        button("Apply server settings",()->{
                            try{JSONObject data=new JSONObject(s.toString());for(Map.Entry<String,Spinner> e:controls.entrySet())data.put(e.getKey(),((Integer[])e.getValue().getTag())[e.getValue().getSelectedItemPosition()]);
                                data.put("probe_enabled",permit.isChecked()?1:0);
                                new AlertDialog.Builder(this).setTitle("Apply verified gateway settings?").setMessage("Changes future expiry and cloud access policy on the existing D1. An active cloud tools lease is invalidated; arming is local only.")
                                    .setPositiveButton("Apply",(d,w)->request("settings",json("settings",data),r->{managed=r;show("policy");})).setNegativeButton("Cancel",null).show();
                            }catch(Exception ignored){toast("Invalid selection");}
                        });
                        button("Revoke gateway OAuth sessions",()->new AlertDialog.Builder(this).setTitle("Disconnect existing OAuth sessions?")
                            .setMessage("Invalidates stored access/refresh tokens, authorization codes, pending grants and current pairing code. You will need a new pairing code and may need to reconnect the plugin.")
                            .setPositiveButton("Revoke",(d,w)->request("revoke",json("confirm","REVOKE"),r->{managed=r;show("policy");})).setNegativeButton("Cancel",null).show());
                    }
                }else if(managed!=null)note("Not verified: "+McaLogs.safe(managed.optString("error")));
                row("Gateway maintenance","Upgrade or recover the existing gateway","gateway");
                note("TLS, exact callback, PKCE, single-use pairing and device-key authentication remain required. Manual approval is the default; direct command mode requires a separate explicit local arm.");
                break;
            case "guide":
                title("Configuration guide");
                note("Choose a goal. Its linked requirements are drawn from the same configuration model as the settings views.");
                renderKnowledge(true);
                break;
            case "knowledge":
                title("Settings and relationships");
                note("One definition per setting. Topics are linked views of existing controls, not copied configuration values.");
                renderKnowledge(false);
                break;
            case "diag":
                title("Diagnostics");
                row("Configuration guide","Check the actual prerequisites for a capability","guide");
                button("Run authenticated gateway status check",()->request("inspect",null,r->{managed=r;show("diag");}));
                if(managed!=null&&managed.optBoolean("ok")){
                    field("Gateway","Authenticated · "+managed.optString("state","policy checked; pairing not checked"));
                    JSONObject counts=managed.optJSONObject("counts");if(counts!=null){field("Active OAuth state","Access: "+counts.optInt("access")+" · Refresh: "+counts.optInt("refresh")+"\nRequests: "+counts.optInt("requests")+" · Codes: "+counts.optInt("codes"));}
                    JSONObject events=managed.optJSONObject("events");if(events!=null){text("Gateway event counts",18,FG);for(Iterator<String> it=events.keys();it.hasNext();){String k=it.next();JSONObject e=events.optJSONObject(k);if(e!=null)field(k,e.optInt("count")+" · "+new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm",Locale.US).format(new Date(e.optLong("last_seen")*1000L)));}}
                }else if(managed!=null)note("Gateway: "+McaLogs.safe(managed.optString("error")));
                String log=McaLogs.read(this);text("Recent local events",18,FG);note(log.isEmpty()?"No local events yet.":log);
                button("Copy redacted diagnostic report",()->copy(report()));
                button("Clear local event history",()->new AlertDialog.Builder(this).setTitle("Clear local event history?").setPositiveButton("Clear",(d,w)->{McaLogs.clear(this);show("diag");}).setNegativeButton("Cancel",null).show());
                note("No raw OAuth request URLs, credentials, command arguments or outputs are logged here.");
                break;
            case "backup":
                title("Backup & maintenance");
                note("Export and restore non-secret device preferences only. No gateway credentials, Cloudflare token, server policy, command output or account ID is included.");
                button("Export local settings",()->{Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"MCA-local-settings.json");startActivityForResult(i,EXPORT);});
                button("Import local settings",()->{if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop both services before restoring");return;}Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE);startActivityForResult(i,IMPORT);});
                button("Restore local defaults",()->new AlertDialog.Builder(this).setTitle("Reset local dashboard settings?").setMessage("Stops are required first. Gateway credentials and server policy are retained. Background and boot switches are reset.")
                    .setPositiveButton("Reset",(d,w)->{if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop both services first");return;}config.p.edit().clear().putBoolean("migrated_v45",true).apply();show("backup");}).setNegativeButton("Cancel",null).show());
                row("Gateway recovery & upgrade","Existing gateway identity and protected profile recovery","gateway");
                note("Termux files, existing APK data and original private gateway configuration are not deleted.");
                break;
        }
        operation.setText(busy?"Working…":"");operation.setVisibility(busy?View.VISIBLE:View.GONE);updateLive();
    }
    private void observe(String mode,JSONObject result){
        if(!active)return;
        // Extract bounded metadata only; never retain a credential or a tool payload.
        Observation observed=new Observation(result);
        if("local".equals(mode)||"recover".equals(mode)||"import".equals(mode))observations.put("profile",observed);
        if("local".equals(mode))profile=result;
        if("cloud_status".equals(mode))cloudState=result;
        if("inspect".equals(mode)||"policy_status".equals(mode))managed=result;
        if("cloud_status".equals(mode))observations.put("gateway",observed);
        if(Arrays.asList("inspect","settings","revoke").contains(mode))observations.put("oauth",observed);
        if("policy_status".equals(mode)||("inspect".equals(mode)||"settings".equals(mode)||"revoke".equals(mode))&&observed.ok)observations.put("policy",observed);
        if(Arrays.asList("key_status","key_rotate","key_revoke").contains(mode))observations.put("key",observed);
        if("key_status".equals(mode))keyState=result;
    }
    private Observation recent(String key){
        Observation o=observations.get(key);
        return o!=null&&McaConfiguration.fresh(SystemClock.elapsedRealtime(),o.time,OBSERVATION_MS)?o:null;
    }
    private McaConfiguration.Fact observed(String key,String yes){
        Observation o=recent(key);
        if(o==null)return McaConfiguration.unknown("Not recently checked; use Check gateway readiness");
        return o.ok?McaConfiguration.ready(yes):McaConfiguration.maintenanceFor("profile".equals(key)?o.error:"","gateway".equals(key)?o.error:"").isEmpty()?McaConfiguration.unknown("Check failed · "+o.error):McaConfiguration.action("Check failed · "+o.error);
    }
    private String authFor(McaProofService.SessionView session){
        return session==null?sessionAuth:session.auth;
    }
    private void renderKnowledge(boolean guide){
        String[] choices=guide?new String[knowledge.goals.size()]:McaConfiguration.TOPICS;
        if(guide)for(int i=0;i<choices.length;i++)choices[i]=knowledge.goals.get(i).label;
        final int selected=guide?goalIndex:topicIndex;
        Spinner choice=selector(guide?"Objective":"Topic",choices,selected);
        choice.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> p){}
            public void onItemSelected(AdapterView<?> p,View v,int i,long id){
                if(i==(guide?goalIndex:topicIndex))return;
                if(guide)goalIndex=i;else topicIndex=i;
                show(guide?"guide":"knowledge");
            }
        });
        McaProofService.SessionView session=McaProofService.confirmedSession();
        renderedAuth=authFor(session);
        List<McaConfiguration.Unit> units=guide?knowledge.chain(knowledge.goals.get(goalIndex),authFor(session)):knowledge.view(McaConfiguration.TOPICS[topicIndex]);
        knowledgeSummary=text("",16,ACCENT);
        note("Local session grants are shown only after gateway-acknowledged arming. Remote checks are historical for up to 90 seconds; a successful check does not prove client discovery or tool execution.");
        button("Check gateway readiness",this::checkReadiness);
        if(!guide)button("Open configuration guide",()->show("guide"));
        LinkedHashSet<String> routes=new LinkedHashSet<>();
        for(McaConfiguration.Unit u:units)routes.add(u.route);
        if(guide){
            text("Next necessary controls",17,FG);
            neededControls=new LinearLayout(this);neededControls.setOrientation(LinearLayout.VERTICAL);body.addView(neededControls);
        }else for(String route:routes)button("Open "+routeLabel(route),()->show(route));
        for(McaConfiguration.Unit u:units){
            text(u.label,17,FG);
            TextView state=text("",14,MUTED);knowledgeStatus.put(u.id,state);
            note(u.purpose+"\nSource: "+u.authority+" · Control: "+routeLabel(u.route));
            List<String> requires=new ArrayList<>(u.requires);
            if("auth".equals(u.id)&&Arrays.asList("key","oauth").contains(authFor(session)))requires.add(authFor(session));
            if(!requires.isEmpty()){
                List<String> labels=new ArrayList<>();
                for(String id:requires)labels.add(knowledge.require(id).label);
                note("Depends on: "+String.join(" · ",labels));
            }
        }
        updateKnowledge();
    }
    private String routeLabel(String route){
        switch(route){
            case "home":return "Dashboard";
            case "gateway":return "Gateway & profile";
            case "service":return "Connection & service";
            case "session":return "Authorized session";
            case "tools":return "Tools & permissions";
            case "network":return "Network";
            case "policy":return "Security policy";
            case "apikey":return "API key settings";
            case "oauth":return "OAuth & pairing";
            case "commands":return "Local command approval";
            case "backup":return "Backup & maintenance";
            case "diag":return "Diagnostics";
            case "settings":return "Configuration";
            default:return "Connection setup";
        }
    }
    private void checkReadiness(){
        if(busy){toast("Another gateway operation is running");return;}
        // The same private helper is serialized with the live listener; don't
        // contend with ongoing cloud work or start/re-arm anything here.
        if(McaProofService.running||McaProofService.cloudActive||tunnelActive()){
            toast("Stop active services before refreshing remote readiness checks");return;
        }
        updateKnowledge();
        readinessStep(McaConfiguration.requiredChecks(knowledgeStatus.keySet()),0);
    }
    private void readinessStep(List<String> modes,int index){
        if(index>=modes.size()||!active||!("guide".equals(page)||"knowledge".equals(page)))return;
        if(McaProofService.running||McaProofService.cloudActive||tunnelActive())return;
        if(!"local".equals(modes.get(index))&&!config.eligible(this))return;
        request(modes.get(index),null,r->{
            updateKnowledge();
            if("local".equals(modes.get(index))&&!r.optBoolean("ok"))return;
            readinessStep(modes,index+1);
        });
    }
    private void updateKnowledge(){
        if(knowledgeSummary==null)return;
        McaProofService.SessionView session=McaProofService.confirmedSession();
        if("guide".equals(page)&&!renderedAuth.equals(authFor(session))){show("guide");return;}
        List<McaConfiguration.Fact> results=new ArrayList<>();
        Map<String,McaConfiguration.Fact> facts=new LinkedHashMap<>();
        for(Map.Entry<String,TextView> e:knowledgeStatus.entrySet()){
            McaConfiguration.Fact fact=knowledgeFact(e.getKey(),session);
            results.add(fact);facts.put(e.getKey(),fact);
            String label=fact.state==McaConfiguration.State.READY?"Verified / satisfied":fact.state==McaConfiguration.State.ACTION?"Action needed":fact.state==McaConfiguration.State.UNKNOWN?"Not verified":"Information";
            e.getValue().setText(label+" · "+fact.detail);
            e.getValue().setTextColor(fact.state==McaConfiguration.State.READY?ACCENT:fact.state==McaConfiguration.State.ACTION?0xffffb58b:MUTED);
        }
        if("guide".equals(page)){
            McaConfiguration.State outcome=McaConfiguration.aggregate(results);
            guideOutcome=outcome==McaConfiguration.State.ACTION?"Requirements need attention":outcome==McaConfiguration.State.UNKNOWN?"Some requirements are unverified":"Listed requirements satisfied; tool execution unverified";
            List<McaConfiguration.Unit> units=new ArrayList<>();
            for(String id:facts.keySet())units.add(knowledge.require(id));
            List<String> routes=new ArrayList<>(McaConfiguration.neededRoutes(units,facts));
            Observation profile=recent("profile"),gateway=recent("gateway");
            String repair=McaConfiguration.maintenanceFor(facts.containsKey("profile")&&profile!=null?profile.error:"",facts.containsKey("gateway")&&gateway!=null?gateway.error:"");
            routes.add("repair:"+repair);
            if(neededControls!=null&&!routes.equals(lastRoutes)){
                neededControls.removeAllViews();lastRoutes=routes;
                if(!repair.isEmpty())text(neededControls,"recover".equals(repair)?"Private profile unavailable; verify recovery prerequisites.":"Gateway upgrade indicated by support check.",14,MUTED);
                if(routes.size()==1)text(neededControls,"No additional local controls indicated. Complete any client-side checks below.",14,MUTED);
                for(String route:routes)if(!route.startsWith("repair:"))button(neededControls,"Open "+routeLabel(route),()->show(route));
            }
        }else guideOutcome=knowledgeStatus.size()+" linked configuration definitions";
        knowledgeSummary.setVisibility(View.GONE);updateLive();
    }
    private McaConfiguration.Fact knowledgeFact(String id,McaProofService.SessionView session){
        boolean armed=session!=null;
        boolean globalReadOnly=config.bool("readonly");
        String auth=authFor(session);
        Observation p=recent("policy"),k=recent("key"),o=recent("oauth");
        if(Arrays.asList(McaSettings.TOOLS).contains(id)&&!"mobile_ping".equals(id)){
            boolean configured=Arrays.asList(config.allowedTools().split(",")).contains(id);
            McaConfiguration.Fact grant=McaConfiguration.tool(armed,armed&&session.tools.contains(id),configured);
            String executable=McaConfiguration.optionalExecutable(id);
            if(!executable.isEmpty()&&grant.state!=McaConfiguration.State.ACTION){
                return McaConfiguration.unknown(grant.detail+" · "+(new File(getFilesDir(),"usr/bin/"+executable).isFile()?"Executable present; operation unverified":"Executable not found at standard Termux path"));
            }
            return grant;
        }
        if(Arrays.asList(McaAndroidService.TOOLS).contains(id)){
            boolean scoped=sessionNative&&McaAndroidService.validScope(this,nativePackage);
            boolean configured=scoped&&(!McaConfiguration.isNativeWrite(id)||!nativeReadOnly&&!globalReadOnly);
            return McaConfiguration.tool(armed,armed&&session.tools.contains(id),configured);
        }
        switch(id){
            case "python":return McaConfiguration.gate(new File(getFilesDir(),"usr/bin/python").isFile(),"Python executable present","Install Python in Termux (pkg install python); see service / tunnel setup");
            case "profile":return observed("profile","Local private profile read, not live gateway proof");
            case "network":return McaConfiguration.gate(config.eligible(this),config.networkLabel(this)+" eligible under "+config.network(),"Network does not satisfy "+config.network()+" policy");
            case "gateway":return observed("gateway","Authenticated extended relay v3 check passed");
            case "policy":
                if(p==null)return McaConfiguration.unknown("Server policy not recently checked");
                if(!p.ok||p.policy<0)return McaConfiguration.unknown("Policy check unverified · "+p.error);
                return McaConfiguration.gate(p.policy==1,"Phone proof and armed tools permitted at check","Gateway access disabled");
            case "catalog":
                return McaConfiguration.unknown("30 bundled tools; authenticated ChatGPT tools/list must be checked in the client");
            case "account":return config.account().isEmpty()?McaConfiguration.info("Not saved; needed only for upgrade/recovery"):McaConfiguration.info("Owner account ID saved locally");
            case "key":
                if(k==null)return McaConfiguration.unknown("Key status not recently checked");
                if(!k.ok)return McaConfiguration.unknown("Key check failed · "+k.error);
                return McaConfiguration.gate(k.active&&SystemClock.elapsedRealtime()-k.time<k.seconds*1000L,"API key record active at check","Key not active or validity elapsed");
            case "keyValidity":return McaConfiguration.info("Choose validity when generating or rotating a key");
            case "oauth":
                return o!=null&&o.ok?McaConfiguration.unknown("Gateway device/pairing state checked; connected OAuth client and grant not verified here"):McaConfiguration.unknown(o!=null?"OAuth pairing check unverified · "+o.error:"Verify gateway and OAuth connection in ChatGPT");
            case "pair":
                if(o==null||!o.ok)return McaConfiguration.unknown("Pairing state not recently verified");
                return McaConfiguration.gate("available".equals(o.state)&&SystemClock.elapsedRealtime()-o.time<o.seconds*1000L,"Available code at check","No valid unused code; renew only for a new connection");
            case "auth":return McaConfiguration.gate(Arrays.asList("key","oauth").contains(auth),("key".equals(auth)?"API key":"OAuth")+(armed?" in confirmed lease":" selected for next session"),"Choose API key or OAuth in Authorized session");
            case "client":return McaConfiguration.unknown("Confirm the connected plugin, matching authentication and 30-tool discovery in ChatGPT");
            case "idle":return McaConfiguration.gate(armed||!McaProofService.running&&!McaProofService.cloudActive&&!tunnelActive(),armed?"Active lease already present":"Other services stopped","Stop other services or wait for session transition");
            case "notifications":
                android.app.NotificationManager nm=getSystemService(android.app.NotificationManager.class);
                android.app.NotificationChannel channel=nm==null?null:nm.getNotificationChannel("mca_phone_proof");
                return McaConfiguration.gate(nm!=null&&nm.areNotificationsEnabled()&&(channel==null||channel.getImportance()!=android.app.NotificationManager.IMPORTANCE_NONE),"Notifications permitted","Enable Termux MCA notifications / proof channel");
            case "lease":return McaConfiguration.gate(armed,armed?session.seconds+" sec remaining · "+(session.direct?"direct commands":"manual commands"):"","No confirmed active local lease; arm explicitly");
            case "extend":return armed?McaConfiguration.info("Extend locally from Dashboard while lease is active"):McaConfiguration.info("No active lease to extend");
            case "disarm":return McaConfiguration.info("Available on Dashboard; always use it to stop work");
            case "readonly":return McaConfiguration.info(globalReadOnly?"Read-only enabled (next session)":"Write tools may be selected (next session)");
            case "tools":return McaConfiguration.info((config.allowedTools().isEmpty()?0:config.allowedTools().split(",").length)+" / 21 selected for next session; mobile_ping is separate");
            case "direct":
                return armed?McaConfiguration.gate(session.direct,"Direct mode confirmed in active lease","Current lease uses manual approval; stop and re-arm if required"):
                    McaConfiguration.action(globalReadOnly?"Disable global read-only and enable both command tools first":"Enable both command tools and explicitly confirm direct mode when arming");
            case "native":
                return McaConfiguration.gate(armed?session.nativeScoped:sessionNative,armed?"Android included in lease":"Android selected for next session","Enable Include Android interaction at session setup");
            case "accessibility":return McaConfiguration.gate(McaAndroidService.connected(),"Service connected","Enable Android accessibility and return");
            case "scope":return McaConfiguration.gate(armed?session.nativeScoped:sessionNative&&McaAndroidService.validScope(this,nativePackage),armed?"App scope included in active lease":"Valid app scope selected for next session","Choose an eligible app or all supported apps");
            case "nativeReadOnly":return McaConfiguration.gate(armed?!session.nativeReadOnly:!nativeReadOnly&&!globalReadOnly,"Native changes permitted within scope","Disable native and global read-only for UI actions; re-arm if active");
            case "screenshot":return McaConfiguration.gate(Build.VERSION.SDK_INT>=34,"Android version supports safe window capture","Android 14+ required");
            case "snapshot":return McaConfiguration.gate(McaAndroidService.freshSnapshotAvailable(),"Time-valid snapshot; current screen and app still checked at action","Read the current screen in ChatGPT; use one action within 60 seconds");
            case "approval":return McaConfiguration.info("Each read, screenshot and action still requires appropriate local approval");
            case "proof":return McaProofService.running?McaConfiguration.info("Listener running · "+McaProofService.status):McaConfiguration.action("Start harmless proof listener, or arm cloud tools for a session");
            case "mobile_ping":return McaProofService.running&&McaProofService.acknowledgements>0?McaConfiguration.ready(McaProofService.acknowledgements+" challenge(s) acknowledged in current listener"):McaConfiguration.unknown("A new unique challenge must be tested from ChatGPT");
            case "commands":return armed?McaConfiguration.gate(!session.direct,"Manual mode · local terminal approval required","Current lease is direct; stop and re-arm in manual mode for review"):McaConfiguration.info("Manual is the default; queue review is local");
            case "tunnel":return McaConfiguration.info(tunnelActive()?"Temporary tunnel active":"Stopped · optional alternative");
            case "advanced":case "auto":case "reconnect":case "boot":case "background_renew":return McaConfiguration.info(config.bool(id)?"Enabled":"Disabled");
            case "arm":return McaConfiguration.info(config.number(id)+" minutes for next session");
            case "pair_poll":case "proof_poll":case "retry":case "timeout":return McaConfiguration.info(config.number(id)+" seconds");
            case "pair_seconds":case "access_seconds":case "refresh_seconds":case "code_seconds":
                // Values are managed on the original policy screen rather than copied here.
                return McaConfiguration.info("Load current values from Security policy");
            default:return McaConfiguration.info("Open the authoritative control when needed");
        }
    }
    private Spinner serverOption(String name,int[] values,int selected,int divisor,String units){
        Integer[] boxed=new Integer[values.length];String[] labels=new String[values.length];int pos=0;
        for(int i=0;i<values.length;i++){boxed[i]=values[i];labels[i]=(values[i]/divisor)+" "+units;if(values[i]==selected)pos=i;}
        Spinner s=selector(name,labels,pos);s.setTag(boxed);return s;
    }
    private String report(){
        String out="MCA "+McaConfiguration.VERSION+"\nNetwork: "+config.networkLabel(this)+"\nProof: "+McaProofService.status+"\nAcknowledgements: "+McaProofService.acknowledgements+"\n";
        if(managed!=null&&managed.optBoolean("ok"))out+="Gateway pairing: "+managed.optString("state","not checked")+"\nCounts: "+managed.optJSONObject("counts")+"\nEvents: "+managed.optJSONObject("events")+"\n";
        else if(managed!=null)out+="Gateway: "+McaLogs.safe(managed.optString("error"))+"\n";
        return out+McaLogs.read(this);
    }
    // Use the cloud listener's exact private path, even if the owner's shell
    // has MCA_STATE_DIR configured for the separate temporary tunnel.
    private String commandCli(){
        File files=getFilesDir();
        return "MCA_STATE_DIR='"+new File(files,"home/.mobile-control-adapter").getPath()+"' '"+
               new File(files,"usr/bin/python").getPath()+"' -I '"+new File(files,"mca-pairing/cloud_tools.py").getPath()+"'";
    }
    private void refreshCommands(){
        if(!active||!("commands".equals(page))||commandList==null||commandRefreshBusy||busy)return;
        commandRefreshBusy=true;nextCommandRefresh=SystemClock.elapsedRealtime()+4000L;
        int g=generation;
        queueState="Refreshing local queue…";updateLive();
        QUEUE.execute(()->{
            JSONObject answer;
            try{answer=McaGatewayClient.execute(this,new JSONObject().put("mode","local_commands"));}
            catch(Exception e){answer=McaGatewayClient.error("LOCAL_QUEUE_UNAVAILABLE");}
            final JSONObject result=answer;
            ui.post(()->{
                commandRefreshBusy=false;
                if(!active||isFinishing()||isDestroyed()||g!=generation||!"commands".equals(page)||commandList==null)return;
                renderCommands(result);
            });
        });
    }
    private void renderCommands(JSONObject result){
        commandList.removeAllViews();
        JSONArray pending=result.optJSONArray("pending"),recent=result.optJSONArray("recent");
        if(!result.optBoolean("ok")||pending==null||recent==null){
            queueState="Queue unavailable · "+McaLogs.safe(result.optString("error","UNCHECKED"));updateLive();
            return;
        }
        int remaining=result.optInt("lease_seconds",0);
        queueState=(remaining>0?"Queue lease: "+remaining+"s":"Queue lease: disarmed or expired")+" · "+("direct".equals(result.optString("command_mode"))?"DIRECT":"manual")+" · "+pending.length()+" pending";updateLive();
        if(pending.length()==0)text(commandList,remaining>0?"No pending cloud commands. New requests appear here automatically.":"No reviewable cloud requests. Arm a new session and request the command again.",14,MUTED);
        for(int i=0;i<pending.length();i++){
            JSONObject item=pending.optJSONObject(i);if(item==null)continue;
            String id=item.optString("id");if(!id.matches("[0-9a-f]{32}")||!"pending".equals(item.optString("state")))continue;
            text(commandList,"Pending · "+item.optInt("seconds_remaining",0)+" sec remaining",16,FG);
            text(commandList,id,13,MUTED);
            button(commandList,"Copy review command & open terminal",()->{copy(commandCli()+" approve "+id);finish();});
            button(commandList,"Copy reject command & open terminal",()->{copy(commandCli()+" reject "+id);finish();});
        }
        if(recent.length()>0)text(commandList,"Recent local records (not reviewable)",16,FG);
        for(int i=0;i<recent.length();i++){
            JSONObject item=recent.optJSONObject(i);if(item==null)continue;
            String id=item.optString("id"),state=item.optString("state");
            if(id.matches("[0-9a-f]{32}")&&Arrays.asList("expired","rejected","finished","running","direct_queued","interrupted").contains(state))
                text(commandList,state+" · "+id,13,MUTED);
        }
    }
    private JSONObject json(String key,Object value){try{return new JSONObject().put(key,value);}catch(Exception e){return new JSONObject();}}
    private void request(String mode,JSONObject extra,Consumer<JSONObject> done){
        if(busy){toast("Another gateway operation is running");return;}
        busy=true;if(operation!=null){operation.setText("Working · "+mode+"…");operation.setVisibility(View.VISIBLE);}int g=generation;
        if(Arrays.asList("recover","import","rotate_secret").contains(mode))observations.clear();
        else if(Arrays.asList("settings","revoke").contains(mode)){observations.remove("policy");observations.remove("oauth");observations.remove("gateway");}
        else if(Arrays.asList("key_rotate","key_revoke").contains(mode)){observations.remove("key");observations.remove("gateway");}
        final JSONObject input=extra==null?new JSONObject():extra;try{input.put("mode",mode);}catch(Exception ignored){}
        QUEUE.execute(()->{JSONObject answer;try{answer=McaGatewayClient.execute(this,input);}catch(Exception e){answer=McaGatewayClient.error("LOCAL_HELPER_FAILED");}
            input.remove("profile");input.remove("token");final JSONObject result=answer;
            McaLogs.add(this,"Gateway "+mode+" · "+(result.optBoolean("ok")?"OK":McaLogs.safe(result.optString("error"))));
            ui.post(()->{busy=false;if(isFinishing()||isDestroyed())return;if(g==generation)observe(mode,result);if(operation!=null){operation.setText(g==generation?(result.optBoolean("ok")?"Check completed":"Not verified · "+McaLogs.safe(result.optString("error"))):"");operation.setVisibility(g==generation?View.VISIBLE:View.GONE);}if(g==generation&&(!mode.startsWith("key_")||active))done.accept(result);else result.remove("api_key");});
        });
    }
    private void onKeyResult(JSONObject result){
        String secret=result.optString("api_key","");result.remove("api_key"); // Never retain in page state or diagnostics.
        keyState=result;show("apikey");
        if(active&&result.optBoolean("ok")&&secret.matches("mca_[0-9a-f]{64}"))showAPIKey(secret);
    }
    private void showAPIKey(String value){
        if(privateDialog!=null)privateDialog.dismiss();
        TextView secret=new TextView(this);secret.setTextSize(16);secret.setPadding(dp(20),dp(16),dp(20),dp(16));
        secret.setSaveEnabled(false);secret.setFreezesText(false);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Private API key · shown once")
            .setView(secret).setPositiveButton("Copy key",(d,w)->copy(secret.getText().toString())).setNegativeButton("Close",null).create();
        if(dialog.getWindow()==null)return;
        dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        secret.setText(value);privateDialog=dialog;
        dialog.setOnDismissListener(d->{secret.setText("");if(privateDialog==dialog)privateDialog=null;});
        dialog.show();ui.postDelayed(()->{if(privateDialog==dialog)dialog.dismiss();},60000);
    }
    private void rotateSecret(){
        if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop both services before rotating credentials");return;}
        LinearLayout f=new LinearLayout(this);f.setOrientation(LinearLayout.VERTICAL);f.setPadding(dp(16),0,dp(16),0);
        EditText account=new EditText(this),token=new EditText(this);
        account.setSingleLine(true);account.setSaveEnabled(false);account.setHint("Cloudflare account ID");account.setText(config.account());
        token.setSingleLine(true);token.setSaveEnabled(false);token.setHint("Cloudflare API token");token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        f.addView(account);f.addView(token);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Rotate OAuth client secret")
            .setMessage("Updates only your existing verified proof Worker. You must update the ChatGPT OAuth client secret afterward. Current OAuth tokens are NOT revoked by rotation; use the separate revoke control if needed. The API token is not stored.")
            .setView(f).setPositiveButton("Rotate / recover",(x,w)->{try{
                String id=account.getText().toString().trim();if(id.matches("[0-9A-Fa-f]{32}"))config.p.edit().putString("account",id).apply();
                JSONObject input=new JSONObject().put("account",id).put("token",token.getText().toString().trim());
                token.setText("");account.setText("");request("rotate_secret",input,r->{profile=r;managed=null;keyState=null;show("oauth");toast(r.optBoolean("ok")?"New secret verified; copy it from pairing":"Rotation not verified; check diagnostics");});
            }catch(Exception ignored){}}).setNegativeButton("Cancel",null).create();
        if(d.getWindow()==null)return;d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);privateDialog=d;
        d.setOnDismissListener(x->{token.setText("");account.setText("");privateDialog=null;});d.show();
    }
    private void recoverGateway(){
        if(busy){toast("Another gateway operation is running");return;}
        if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop all sessions before recovery");return;}
        LinearLayout f=new LinearLayout(this);f.setOrientation(LinearLayout.VERTICAL);f.setPadding(dp(16),0,dp(16),0);
        EditText base=new EditText(this),account=new EditText(this),token=new EditText(this);
        EditText[] fields={base,account,token};
        for(EditText e:fields){e.setSingleLine(true);e.setSaveEnabled(false);f.addView(e);}
        base.setHint("Existing Worker HTTPS base (no /mcp-key)");
        base.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        account.setHint("Cloudflare account ID");account.setText(config.account());
        token.setHint("Cloudflare management token");token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        ScrollView sc=new ScrollView(this);sc.addView(f);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Recover existing gateway")
            .setMessage("Only recover your own existing MCA Worker and D1 after losing the local profile. This temporarily makes the gateway unavailable, replaces device/OAuth secrets and the pairing code, revokes old OAuth grants and clears remote leases. The API-key record is unchanged. No new resources are created. Re-enter the same Worker and account to resume an interrupted recovery. The management token is not stored.")
            .setView(sc).setPositiveButton("Recover / resume",(x,w)->{
                try{
                    String id=account.getText().toString().trim(),url=base.getText().toString().trim();
                    if(url.endsWith("/"))url=url.substring(0,url.length()-1);
                    if(url.endsWith("/mcp-key"))url=url.substring(0,url.length()-8);
                    else if(url.endsWith("/mcp"))url=url.substring(0,url.length()-4);
                    if(!id.matches("[0-9A-Fa-f]{32}")){toast("Invalid account ID");return;}
                    if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop all sessions first");return;}
                    JSONObject input=new JSONObject().put("account",id).put("base",url).put("token",token.getText().toString().trim()).put("confirm","RECOVER");
                    for(EditText e:fields)e.setText("");
                    config.p.edit().putString("account",id).apply();
                    request("recover",input,r->{profile=r;managed=null;keyState=null;cloudState=null;show("gateway");
                        if(r.optBoolean("ok"))toast(r.optBoolean("api_key_active")?"Recovered. Existing API key active; all sessions disarmed.":"Recovered. Generate an API key if needed.");
                        else toast("Recovery not verified. Check status or resume using the same gateway.");});
                }catch(Exception ignored){toast("Invalid recovery settings");}
            }).setNegativeButton("Cancel",null).create();
        if(d.getWindow()==null)return;d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);privateDialog=d;
        d.setOnDismissListener(x->{for(EditText e:fields)e.setText("");if(privateDialog==d)privateDialog=null;});d.show();
    }
    private void importProfile(){
        if(tunnelActive()||McaProofService.running||McaProofService.cloudActive){toast("Stop both services before changing profile");return;}
        LinearLayout f=new LinearLayout(this);f.setOrientation(LinearLayout.VERTICAL);f.setPadding(dp(16),0,dp(16),0);
        String[] hints={"Existing Worker HTTPS base","OAuth client secret (64 hex)","Device key (64 hex)","Current pairing code (64 hex)"};EditText[] fields=new EditText[hints.length];
        for(int i=0;i<hints.length;i++){EditText e=new EditText(this);e.setSingleLine(true);e.setHint(hints[i]);e.setSaveEnabled(false);if(i>0)e.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);f.addView(e);fields[i]=e;}
        if(profile!=null&&profile.optBoolean("ok"))fields[0].setText(profile.optString("base"));
        ScrollView sc=new ScrollView(this);sc.addView(f);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Verify and replace local profile").setMessage("Only enter credentials for your own existing proof Worker. The supplied credentials are sent to that HTTPS host for verification; previous credentials are never forwarded.")
            .setView(sc).setPositiveButton("Verify & replace",(x,w)->{
                JSONObject p=new JSONObject();String[] keys={"base","client_secret","device_key","pair"};
                try{for(int i=0;i<keys.length;i++){p.put(keys[i],fields[i].getText().toString().trim());fields[i].setText("");}request("import",json("profile",p),r->{profile=r;managed=null;keyState=null;show("gateway");});}catch(Exception ignored){}
            }).setNegativeButton("Cancel",null).create();
        if(d.getWindow()==null)return;d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);privateDialog=d;
        d.setOnDismissListener(x->{for(EditText e:fields)e.setText("");privateDialog=null;});d.show();
    }
    private void copy(String value){
        if(value==null||value.isEmpty())return;
        ClipboardManager c=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);if(c==null)return;ClipData clip=ClipData.newPlainText("MCA configuration",value);
        PersistableBundle extras=new PersistableBundle();extras.putBoolean("android.content.extra.IS_SENSITIVE",true);clip.getDescription().setExtras(extras);c.setPrimaryClip(clip);toast("Copied");
    }
    private void toast(String s){Toast.makeText(this,s,Toast.LENGTH_SHORT).show();}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);if(result!=RESULT_OK||data==null||data.getData()==null)return;
        try{
            if(request==EXPORT){try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){if(out==null)throw new IOException();out.write(config.snapshot().toString(2).getBytes(StandardCharsets.UTF_8));}toast("Non-secret settings exported");}
            else if(request==IMPORT){
                ByteArrayOutputStream bytes=new ByteArrayOutputStream();try(InputStream in=getContentResolver().openInputStream(data.getData())){if(in==null)throw new IOException();byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1){if(bytes.size()+n>16384)throw new IOException();bytes.write(b,0,n);}}
                JSONObject settings=new JSONObject(new String(bytes.toByteArray(),StandardCharsets.UTF_8));
                new AlertDialog.Builder(this).setTitle("Restore local settings?").setMessage("Applies only validated local preferences. Boot and background renewal remain disabled until explicitly enabled again.")
                    .setPositiveButton("Restore",(d,w)->{try{if(tunnelActive()||McaProofService.running||McaProofService.cloudActive)throw new IOException();config.restore(settings);toast("Settings restored");show("backup");}catch(Exception e){toast("Restore not applied");}}).setNegativeButton("Cancel",null).show();
            }
        }catch(Exception e){toast("File operation not verified");}
    }
    @Override protected void onResume(){super.onResume();active=true;nextCommandRefresh=0;ui.post(tick);if("apikey".equals(page)&&!busy){keyState=null;show("apikey");request("key_status",null,this::onKeyResult);}}
    @Override protected void onPause(){active=false;observations.clear();ui.removeCallbacks(tick);if(privateDialog!=null)privateDialog.dismiss();super.onPause();}
    @Override public void onBackPressed(){if(!"home".equals(page))show(parentPage(page));else super.onBackPressed();}
}
