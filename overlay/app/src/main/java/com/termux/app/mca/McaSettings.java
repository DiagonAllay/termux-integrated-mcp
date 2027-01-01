package com.termux.app.mca;

import android.content.*;
import android.net.*;
import org.json.*;
import java.util.*;

/** Non-secret, bounded local preferences. No API tokens or proof credentials here. */
final class McaSettings {
    static final String PREFS="mca_dashboard_v46";
    static final String[] TOOLS={"mobile_ping","mobile_status","mobile_run_diagnostic","mobile_list_notes","mobile_read_note","mobile_create_note","mobile_battery_status","termux_capabilities","termux_system_info","termux_storage_info","termux_packages","termux_list_files","termux_read_text","termux_hash_file","termux_create_text","termux_make_directory","termux_toast","termux_notify","termux_vibrate","termux_request_command","termux_command_result"};
    static final Set<String> WRITE=new HashSet<>(Arrays.asList("mobile_create_note","termux_create_text","termux_make_directory","termux_toast","termux_notify","termux_vibrate","termux_request_command"));
    static final String[] BOOL={"advanced","auto","background_renew","reconnect","boot","readonly"};
    static final Map<String,int[]> INTS=new LinkedHashMap<>();
    static {INTS.put("pair_poll",new int[]{15,30,60,120});INTS.put("proof_poll",new int[]{1,2,3,5});INTS.put("retry",new int[]{5,15,30,60});INTS.put("timeout",new int[]{5,10,20,30});INTS.put("arm",new int[]{1,3,5});}
    final SharedPreferences p;
    McaSettings(Context c){p=c.getSharedPreferences(PREFS,Context.MODE_PRIVATE);
        if(!p.contains("migrated_v45")){SharedPreferences old=c.getSharedPreferences("app.mca.McaPairingActivity",Context.MODE_PRIVATE);
            SharedPreferences.Editor e=p.edit().putBoolean("migrated_v45",true);
            if(!p.contains("auto")&&old.contains("auto"))e.putBoolean("auto",old.getBoolean("auto",true));e.apply();}
    }
    boolean bool(String k){boolean def="auto".equals(k)||"reconnect".equals(k);try{return p.getBoolean(k,def);}catch(Exception e){return def;}}
    int number(String k){int def="proof_poll".equals(k)?2:"pair_poll".equals(k)?30:"retry".equals(k)?15:"timeout".equals(k)?20:5;
        try{int x=p.getInt(k,def);for(int a:INTS.get(k))if(x==a)return x;}catch(Exception ignored){}return def;}
    String network(){try{String s=p.getString("network","any");if(Arrays.asList("any","wifi","cellular").contains(s))return s;}catch(Exception ignored){}return "any";}
    String account(){try{String s=p.getString("account","");return s.matches("[0-9A-Fa-f]{32}")?s:"";}catch(Exception e){return "";}}
    boolean tool(String t){try{return p.getBoolean("tool_"+t,true);}catch(Exception e){return false;}}
    String allowedTools(){List<String> v=new ArrayList<>();for(String t:TOOLS)if(tool(t)&&(!bool("readonly")||!WRITE.contains(t)))v.add(t);return String.join(",",v);}
    boolean eligible(Context c){
        try{ConnectivityManager cm=(ConnectivityManager)c.getSystemService(Context.CONNECTIVITY_SERVICE);if(cm==null)return false;Network active=cm.getActiveNetwork();
            NetworkCapabilities cap=cm.getNetworkCapabilities(active);if(cap==null||!cap.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET))return false;
            String n=network();return "any".equals(n)||(!cap.hasTransport(NetworkCapabilities.TRANSPORT_VPN)&&("wifi".equals(n)?cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI):cap.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)));
        }catch(Exception e){return false;}
    }
    String networkLabel(Context c){
        try{ConnectivityManager cm=(ConnectivityManager)c.getSystemService(Context.CONNECTIVITY_SERVICE);NetworkCapabilities cap=cm.getNetworkCapabilities(cm.getActiveNetwork());
            if(cap==null)return "Offline";if(cap.hasTransport(NetworkCapabilities.TRANSPORT_VPN))return "VPN";if(cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI))return "Wi-Fi";if(cap.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR))return "Mobile data";return "Other network";
        }catch(Exception e){return "Network unavailable";}
    }
    JSONObject snapshot()throws JSONException{
        JSONObject j=new JSONObject().put("format","MCA_LOCAL_SETTINGS_V1").put("network",network());
        for(String k:BOOL)j.put(k,bool(k));for(String k:INTS.keySet())j.put(k,number(k));for(String t:TOOLS)j.put("tool_"+t,tool(t));
        // Account ID, endpoint, credentials, and server policy are deliberately excluded.
        return j;
    }
    void restore(JSONObject j)throws JSONException{
        Set<String> expected=new HashSet<>();expected.add("format");expected.add("network");expected.addAll(Arrays.asList(BOOL));expected.addAll(INTS.keySet());for(String t:TOOLS)expected.add("tool_"+t);
        for(Iterator<String> it=j.keys();it.hasNext();)if(!expected.remove(it.next()))throw new JSONException("Unknown setting");
        if(!expected.isEmpty()||!"MCA_LOCAL_SETTINGS_V1".equals(j.getString("format")))throw new JSONException("Format");
        String n=j.getString("network");if(!Arrays.asList("any","wifi","cellular").contains(n))throw new JSONException("Network");
        SharedPreferences.Editor e=p.edit().putString("network",n);
        for(String k:BOOL){if(!(j.get(k) instanceof Boolean))throw new JSONException("Boolean");e.putBoolean(k,!"boot".equals(k)&&!"background_renew".equals(k)&&j.getBoolean(k));}
        for(String k:INTS.keySet()){Object val=j.get(k);if(!(val instanceof Integer))throw new JSONException("Integer");int value=(Integer)val;boolean found=false;for(int x:INTS.get(k))if(x==value)found=true;if(!found)throw new JSONException("Range");e.putInt(k,value);}
        for(String t:TOOLS){if(!(j.get("tool_"+t) instanceof Boolean))throw new JSONException("Tool");e.putBoolean("tool_"+t,j.getBoolean("tool_"+t));}
        if(!e.commit())throw new JSONException("Storage");
    }
}
