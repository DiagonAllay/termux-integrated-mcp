package com.termux.app.mca;

import java.util.*;

/** Pure model tests, independent from Android and without network or credentials. */
public final class McaConfigurationTest {
    static final String[] MOBILE={"mobile_ping","mobile_status","mobile_run_diagnostic","mobile_list_notes","mobile_read_note","mobile_create_note","mobile_battery_status","termux_capabilities","termux_system_info","termux_storage_info","termux_packages","termux_list_files","termux_read_text","termux_hash_file","termux_create_text","termux_make_directory","termux_toast","termux_notify","termux_vibrate","termux_request_command","termux_command_result"};
    static final String[] ANDROID={"android_read_screen","android_screenshot","android_tap","android_type","android_swipe","android_key_action","android_device_status","android_long_press","android_scroll"};
    static void check(boolean pass,String reason){if(!pass)throw new AssertionError(reason);}
    static McaConfiguration.Goal goal(McaConfiguration model,String label){
        for(McaConfiguration.Goal g:model.goals)if(g.label.equals(label))return g;
        throw new AssertionError(label);
    }
    static Set<String> ids(List<McaConfiguration.Unit> list){
        Set<String> out=new LinkedHashSet<>();
        for(McaConfiguration.Unit u:list)check(out.add(u.id),"duplicate "+u.id);
        return out;
    }
    public static void main(String[] args){
        McaConfiguration m=new McaConfiguration(MOBILE,new HashSet<>(Arrays.asList("termux_request_command","termux_create_text")),ANDROID);
        List<McaConfiguration.Unit> all=m.view("All settings");
        Set<String> names=ids(all);int tools=0;
        for(String n:MOBILE){check(names.contains(n),"mobile "+n);tools++;}
        for(String n:ANDROID){check(names.contains(n),"android "+n);tools++;}
        check(tools==30,"exact tool count");
        check(m.view("Connection").contains(m.require("auth"))&&m.view("Authorization").contains(m.require("auth")),"same unit in two views");
        check(m.view("Security").contains(m.require("direct")),"security mapping");
        check(m.view("Android").contains(m.require("scope")),"Android mapping");
        for(McaConfiguration.Goal g:m.goals)for(String auth:Arrays.asList("","key","oauth")){
            List<McaConfiguration.Unit> chain=m.chain(g,auth);Set<String> seen=new HashSet<>();
            for(McaConfiguration.Unit u:chain){
                for(String ref:u.requires)check(seen.contains(ref),"dependency ordered before "+u.id+": "+ref);
                if(u.id.equals("auth")&&!auth.isEmpty())check(seen.contains(auth),"dynamic auth dependency");
                check(seen.add(u.id),"chain repeat "+u.id);
            }
        }
        McaConfiguration.Goal direct=goal(m,"Run commands directly");
        Set<String> keyed=ids(m.chain(direct,"key")),oauth=ids(m.chain(direct,"oauth"));
        check(keyed.containsAll(Arrays.asList("key","auth","policy","lease","termux_request_command","termux_command_result","readonly","direct"))&&!keyed.contains("oauth"),"key direct requirements");
        check(oauth.contains("oauth")&&!oauth.contains("key")&&!oauth.contains("pair"),"OAuth uses valid connected grant, not a new pairing");
        Set<String> screen=ids(m.chain(goal(m,"Read Android screen"),"key"));
        check(screen.containsAll(Arrays.asList("accessibility","scope","approval","lease","android_read_screen"))&&!screen.contains("nativeReadOnly")&&!screen.contains("snapshot"),"screen read independent of native write");
        Set<String> capture=ids(m.chain(goal(m,"Take Android screenshot"),"key"));check(capture.contains("screenshot")&&!capture.contains("snapshot"),"Android version constraint");
        Set<String> interaction=ids(m.chain(goal(m,"Interact with Android apps"),"oauth"));check(interaction.containsAll(Arrays.asList("nativeReadOnly","approval","scope","snapshot","android_read_screen")),"UI action restrictions");
        check(!ids(m.chain(goal(m,"Connect using API key"),"oauth")).contains("lease"),"discovery independent of lease");
        Set<String> ping=ids(m.chain(goal(m,"Test phone communication"),""));
        check(!ping.contains("lease")&&!ping.contains("gateway")&&ping.contains("policy"),"ping independent of extended relay");
        check(keyed.contains("gateway"),"extended execution still requires relay");
        Set<String> diagnosis=ids(m.chain(goal(m,"Diagnose or recover gateway"),""));
        check(!diagnosis.contains("recover")&&!diagnosis.contains("upgrade"),"maintenance only when supported by evidence");
        check(McaConfiguration.maintenanceFor("PRIVATE_CONFIG_UNAVAILABLE","").equals("recover"),"profile recovery evidence");
        check(McaConfiguration.maintenanceFor("","CLOUD_TOOLS_UPGRADE_REQUIRED").equals("upgrade"),"upgrade evidence");
        check(McaConfiguration.maintenanceFor("NETWORK","NETWORK").isEmpty(),"transient failures do not imply repair");
        check(McaConfiguration.requiredChecks(ping).equals(Arrays.asList("local","policy_status")),"ping selects independent checks");
        Set<String> keyConnect=ids(m.chain(goal(m,"Connect using API key"),"oauth"));
        check(McaConfiguration.requiredChecks(keyConnect).equals(Arrays.asList("local","cloud_status","policy_status","key_status")),"API key check does not require OAuth");
        Map<String,McaConfiguration.Fact> facts=new HashMap<>();
        for(String id:ping)facts.put(id,McaConfiguration.ready("ok"));
        facts.put("client",McaConfiguration.unknown("client check"));facts.put("mobile_ping",McaConfiguration.unknown("test"));
        check(McaConfiguration.neededRoutes(m.chain(goal(m,"Test phone communication"),""),facts).isEmpty(),"external evidence does not force settings changes");
        facts.put("policy",McaConfiguration.action("disabled"));
        check(McaConfiguration.neededRoutes(m.chain(goal(m,"Test phone communication"),""),facts).equals(Arrays.asList("policy")),"only needed controls");
        check(McaConfiguration.tool(false,false,true).state==McaConfiguration.State.INFO,"selection is not grant");
        check(McaConfiguration.tool(true,false,true).state==McaConfiguration.State.ACTION,"selected but not granted");
        check(McaConfiguration.tool(true,true,false).state==McaConfiguration.State.READY,"actual lease wins");
        check(!McaConfiguration.fresh(1000,-1,900)&&!McaConfiguration.fresh(1000,99,900)&&!McaConfiguration.fresh(1000,1001,900)&&McaConfiguration.fresh(1000,100,900),"freshness bounds");
        check(McaConfiguration.aggregate(Arrays.asList(McaConfiguration.ready("ok"),McaConfiguration.unknown("client")))==McaConfiguration.State.UNKNOWN,"unknown not ready");
        check(McaConfiguration.aggregate(Arrays.asList(McaConfiguration.unknown("client"),McaConfiguration.action("missing")))==McaConfiguration.State.ACTION,"blocked priority");
        try{m.chain(new McaConfiguration.Goal("bad","nonexistent"),"");throw new AssertionError("invalid dependency accepted");}catch(IllegalArgumentException expected){}
        try{new McaConfiguration(new String[]{"mobile_ping","mobile_ping"},Collections.emptySet(),ANDROID);throw new AssertionError("duplicate accepted");}catch(IllegalArgumentException expected){}
        System.out.println("Unified configuration: identity, relationships, conditional chains and evidence semantics verified ("+all.size()+" definitions, 30 tools)");
    }
}
