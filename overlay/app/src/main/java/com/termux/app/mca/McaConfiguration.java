package com.termux.app.mca;

import java.util.*;

/**
 * Configuration knowledge, not execution authority. One definition per concept,
 * multiple semantic views, and dynamic dependency chains; no stored preferences,
 * credentials, network actions, or permission changes.
 */
final class McaConfiguration {
    static final String VERSION="V4.9.8";
    static final String[] TOPICS={"All settings","Connection","Authorization","Security","Android","Connectivity","Diagnostics","Maintenance"};
    enum State { READY, ACTION, UNKNOWN, INFO }
    static final class Fact {
        final State state; final String detail;
        Fact(State state,String detail){this.state=state;this.detail=detail;}
    }
    static final class Unit {
        final String id,label,route,purpose,authority;
        final List<String> topics,requires;
        Unit(String id,String label,String route,String authority,String purpose,String topics,String... requires){
            this.id=id;this.label=label;this.route=route;this.authority=authority;this.purpose=purpose;
            this.topics=Collections.unmodifiableList(Arrays.asList(topics.split("\\|")));
            this.requires=Collections.unmodifiableList(Arrays.asList(requires));
        }
    }
    static final class Goal {
        final String label;final List<String> roots;
        Goal(String label,String... roots){this.label=label;this.roots=Collections.unmodifiableList(Arrays.asList(roots));}
    }
    private final LinkedHashMap<String,Unit> units=new LinkedHashMap<>();
    final List<Goal> goals;
    McaConfiguration(String[] mobileTools,Set<String> writes,String[] androidTools){
        add("python","Termux Python","service","Device","The existing private gateway helper requires Python.","Connection|Connectivity|Maintenance");
        add("profile","Private gateway profile","gateway","Private local profile","Worker identity and device authentication; never expose credentials.","Connection|Security|Maintenance","python");
        add("network","Network selection","network","Local preference + Android network","Select an eligible network for gateway requests.","Connection|Connectivity|Diagnostics");
        add("gateway","Gateway support","gateway","Authenticated gateway check","Verify the existing Worker and D1 support the extended relay.","Connection|Diagnostics|Maintenance","profile","network");
        add("policy","Gateway access master switch","policy","Gateway D1 policy","Must allow phone proof and armed tools; changes invalidate an active lease.","Connection|Security|Authorization","profile","network");
        add("catalog","Tool catalog","connect","Gateway protocol + client discovery","30 names in the bundled production catalog; client discovery still needs verification.","Connection|Diagnostics","gateway","policy");
        add("account","Cloudflare account ID","gateway","Local preference","Owner account for authenticated upgrade or recovery, not daily execution.","Connection|Maintenance");
        add("key","API key authentication","apikey","Gateway key status","Bearer credential on /mcp-key; alternative to OAuth.","Connection|Security","profile","network");
        add("keyValidity","New API key validity","apikey","Gateway key policy","Select validity in the existing key generation control; independent of arm duration.","Connection|Security","key");
        add("oauth","OAuth authentication","oauth","Gateway + connected client","Client ID, protected secret, pinned redirect and PKCE on /mcp; alternative to API key.","Connection|Security","profile","network");
        add("pair","Pairing code","oauth","Gateway pairing state","Single-use code for a new OAuth connection. Not required on every session.","Connection|Security","oauth");
        add("auto","Auto-renew unused expired pairing code","oauth","Local preference","Refresh only expired unused codes; not used or locked codes.","Connection|Connectivity","pair");
        add("pair_poll","Pairing status interval","oauth","Local preference","Controls how often pairing is checked while its screen is open.","Connection|Connectivity");
        add("pair_seconds","New pairing code validity","policy","Gateway D1 policy","Applies only to newly issued pairing codes.","Connection|Security");
        add("access_seconds","OAuth access token validity","policy","Gateway D1 policy","Applies to future OAuth access tokens; does not arm the phone.","Connection|Security");
        add("refresh_seconds","OAuth refresh token validity","policy","Gateway D1 policy","Advanced server setting; applies to future refresh tokens.","Connection|Security");
        add("code_seconds","OAuth authorization code validity","policy","Gateway D1 policy","Advanced server setting; applies to future authorization codes.","Connection|Security");
        add("auth","Session authentication method","session","Local session selection","Choose the same method as the connected client; not a second login.","Authorization|Connection|Security");
        add("client","ChatGPT connection","connect","External client evidence","The phone cannot prove which client is using a key or whether ChatGPT has refreshed its catalog.","Connection|Diagnostics");
        add("idle","Session availability","session","Live local state","Stop a proof listener or temporary tunnel before arming cloud tools.","Authorization|Connectivity");
        add("notifications","Foreground notifications","service","Android permission","Foreground service needs its notification and channel enabled.","Authorization|Connectivity");
        add("arm","Local arm duration","session","Local preference","Set the next lease duration; extension is a separate local confirmation.","Authorization|Security");
        add("lease","Confirmed active local lease","session","Verified local session","Only an explicit locally armed, gateway-acknowledged lease authorizes extended calls.","Authorization|Security|Diagnostics","gateway","policy","auth","network","notifications","arm","idle");
        add("extend","Extend active session","home","Owner local confirmation","Repeat locally without changing scope, authentication or mode; requires a current lease.","Authorization|Security","lease");
        add("disarm","Stop & disarm all sessions","home","Owner local action","Stops the proof, cloud tools and temporary tunnel; does not undo completed actions.","Authorization|Security");
        add("readonly","Global read-only","tools","Local preference","Restricts next session's write tools; does not modify an active lease.","Authorization|Security");
        add("tools","Mobile & Termux tool selection","tools","Local preference","Select from the 21 existing tools; mobile ping has its separate proof route.","Authorization");
        add("direct","Full direct command execution","session","Ephemeral local session mode","Off by default; explicit local confirmation. Full Termux permissions, not sandboxed.","Authorization|Security","lease","termux_request_command","termux_command_result","readonly");
        add("native","Include Android interaction","session","Ephemeral local session selection","Nine existing tools require local accessibility and app scope.","Android|Authorization","lease");
        add("accessibility","Android accessibility","session","Android service state","Enable the Termux MCA accessibility service in Android settings.","Android|Authorization","native");
        add("scope","Application scope","session","Local authorization scope","One eligible app or all supported user-installed apps; protected/system windows unavailable.","Android|Authorization|Security","accessibility");
        add("nativeReadOnly","Native read-only restriction","session","Local authorization scope","Read-only mode restricts native changes; each read or action still requires local approval.","Android|Authorization|Security","scope","readonly");
        add("screenshot","Safe window screenshot support","session","Android version","Safe app-window screenshots require Android 14 or newer.","Android|Diagnostics","scope");
        add("snapshot","Fresh one-use Android snapshot","session","Native runtime","Read the current eligible app using android_read_screen; one action within 60 seconds, unchanged app and screen required.","Android|Authorization","android_read_screen");
        add("approval","Per-action Android approval","session","Owner action","Approve each native screen read, screenshot or interaction on the phone.","Android|Authorization|Security","scope");
        add("proof","Phone proof listener","service","Live local service","A harmless ping listener is not a cloud tool lease.","Connectivity|Diagnostics","profile","policy","network","notifications");
        add("proof_poll","Phone proof / cloud polling","service","Local preference","Controls existing request retrieval cadence.","Connectivity");
        add("reconnect","Automatic proof retry","network","Local preference","Retry harmless proof connectivity, never automatically re-arm cloud tools.","Connectivity");
        add("retry","Retry interval","network","Local preference","Time between proof connectivity retries.","Connectivity","reconnect");
        add("timeout","HTTPS request timeout","network","Local preference","Bounds each existing HTTPS helper request.","Connectivity");
        add("boot","Start proof after boot","service","Local preference","Only the harmless proof listener; off by default.","Connectivity|Security","notifications");
        add("background_renew","Background pairing renewal","service","Local preference","Optional; runs only in harmless proof-only listener mode with auto-renew enabled, not in an armed cloud session.","Connectivity|Security","auto","proof");
        add("commands","Local command approval and results","commands","Private local queue","Pending manual requests require terminal approval; direct receipts and results are separate.","Authorization|Diagnostics","termux_request_command","termux_command_result");
        add("tunnel","Temporary tunnel","service","Independent service","Alternative transport with its own pairing and local arm; manual command approval only.","Connection|Connectivity");
        add("upgrade","Upgrade existing gateway","gateway","Owner maintenance","Verify support before upgrading the same Worker and D1; no new resources.","Maintenance|Connection","account");
        add("recover","Recover or import gateway profile","gateway","Owner maintenance","Verified recovery of the existing Worker; recovery rotates device/OAuth credentials and revokes old OAuth grants, retaining API-key record.","Maintenance|Security","account");
        add("keyRotate","Generate / rotate / revoke API key","apikey","Owner security action","Key rotation or revocation affects API-key requests, not existing OAuth grants.","Security|Maintenance","key");
        add("oauthRotate","Rotate OAuth client secret","oauth","Owner security action","Advanced owner operation; requires updating the connected OAuth client.","Security|Maintenance","oauth");
        add("oauthRevoke","Revoke gateway OAuth sessions","policy","Owner security action","Invalidates OAuth grants, not the API key; pairing may be required again.","Security|Maintenance","oauth");
        add("backup","Local preferences backup / restore","backup","Local file","Only non-secret preferences; no account, private credentials, device lease or server policy.","Maintenance|Security");
        add("advanced","Advanced settings","settings","Local preference","Reveal advanced settings, individual tools and profile import.","Maintenance|Authorization");
        add("events","Diagnostics and local events","diag","Redacted evidence","Inspect gateway and local event history; no command content or secrets.","Diagnostics|Maintenance");
        for(String name:mobileTools){
            if("mobile_ping".equals(name))add(name,name,"service","Proof transport","Unique harmless round-trip; separate from extended tool grant.","Authorization|Diagnostics","proof","client");
            else add(name,name,"tools","Existing tool permission"+(writes.contains(name)?" · write":""),
                "Existing "+group(name)+" capability; selected for the next session or observed in the active lease.",
                "Authorization|"+(writes.contains(name)?"Security":"Diagnostics"),"lease","tools");
        }
        for(String name:androidTools){
            String[] required=isNativeWrite(name)?new String[]{"scope","snapshot","nativeReadOnly","approval"}:
                name.equals("android_device_status")?new String[]{"scope","native"}:
                name.equals("android_screenshot")?new String[]{"scope","screenshot","approval"}:new String[]{"scope","approval"};
            add(name,name,"session","Existing Android authorization","Native tool; Android's local approval and window restrictions remain.",
                "Android|Authorization",required);
        }
        goals=Collections.unmodifiableList(Arrays.asList(
            new Goal("Connect using API key","key","policy","catalog"),
            new Goal("Connect using OAuth","oauth","policy","catalog"),
            new Goal("Pair a new OAuth connection","pair","policy"),
            new Goal("Test phone communication","mobile_ping"),
            new Goal("Read Android screen","client","android_read_screen"),
            new Goal("Take Android screenshot","client","android_screenshot"),
            new Goal("Interact with Android apps","client","android_tap","android_type","android_swipe","android_long_press","android_scroll","android_key_action"),
            new Goal("Run commands with manual review","client","commands"),
            new Goal("Run commands directly","client","direct"),
            new Goal("Read and verify files","client","termux_list_files","termux_read_text","termux_hash_file"),
            new Goal("Create files and folders","client","termux_create_text","termux_make_directory"),
            new Goal("Maintain connectivity","network","proof","proof_poll","reconnect","retry","timeout"),
            new Goal("Diagnose or recover gateway","profile","gateway","policy","events")));
        // Validate all references, including all possible authentication branches.
        for(Unit u:units.values())for(String ref:u.requires)require(ref);
        for(Goal g:goals)chain(g,"");
    }
    private void add(String id,String label,String route,String authority,String purpose,String topics,String... requires){
        if(units.put(id,new Unit(id,label,route,authority,purpose,topics,requires))!=null)throw new IllegalArgumentException("Duplicate configuration identity: "+id);
    }
    Unit require(String id){Unit u=units.get(id);if(u==null)throw new IllegalArgumentException("Unknown configuration identity: "+id);return u;}
    List<Unit> view(String topic){
        List<Unit> result=new ArrayList<>();
        for(Unit u:units.values())if("All settings".equals(topic)||u.topics.contains(topic))result.add(u);
        return Collections.unmodifiableList(result);
    }
    List<Unit> chain(Goal goal,String auth){
        LinkedHashMap<String,Unit> result=new LinkedHashMap<>();
        Set<String> visiting=new HashSet<>();
        for(String root:goal.roots)visit(root,auth,result,visiting);
        return Collections.unmodifiableList(new ArrayList<>(result.values()));
    }
    // Only hard dependencies contribute to a goal chain. Authentication is ONE OF,
    // and evidence-triggered maintenance is presented separately (never executed).
    static List<String> requiredChecks(Collection<String> ids){
        Set<String> checks=new LinkedHashSet<>();
        if(ids.contains("profile"))checks.add("local");
        if(ids.contains("gateway")||ids.contains("catalog"))checks.add("cloud_status");
        if(ids.contains("policy")||ids.contains("events"))checks.add("policy_status");
        if(ids.contains("key"))checks.add("key_status");
        if(ids.contains("oauth")||ids.contains("pair"))checks.add("inspect");
        return Collections.unmodifiableList(new ArrayList<>(checks));
    }
    static String maintenanceFor(String profileError,String gatewayError){
        if("PRIVATE_CONFIG_UNAVAILABLE".equals(profileError))return "recover";
        if("CLOUD_TOOLS_UPGRADE_REQUIRED".equals(gatewayError))return "upgrade";
        return "";
    }
    static List<String> neededRoutes(List<Unit> units,Map<String,Fact> facts){
        LinkedHashSet<String> routes=new LinkedHashSet<>();
        // Required local actions first; unknown evidence is a separate category,
        // not proof of a fault. External observations cannot be fixed by arming.
        for(State state:new State[]{State.ACTION,State.UNKNOWN})for(Unit u:units){
            Fact f=facts.get(u.id);
            if(f!=null&&f.state==state&& !"client".equals(u.id)&& !"catalog".equals(u.id)&& !"mobile_ping".equals(u.id)&& !"snapshot".equals(u.id))routes.add(u.route);
        }
        return Collections.unmodifiableList(new ArrayList<>(routes));
    }
    private void visit(String id,String auth,Map<String,Unit> result,Set<String> visiting){
        if(result.containsKey(id))return;
        if(!visiting.add(id))throw new IllegalArgumentException("Configuration dependency cycle: "+id);
        Unit u=require(id);
        for(String ref:u.requires)visit(ref,auth,result,visiting);
        if("auth".equals(id)&&("key".equals(auth)||"oauth".equals(auth)))visit(auth,auth,result,visiting);
        visiting.remove(id);result.put(id,u);
    }
    static String optionalExecutable(String tool){
        switch(tool){
            case "mobile_battery_status":return "termux-battery-status";
            case "termux_toast":return "termux-toast";
            case "termux_notify":return "termux-notification";
            case "termux_vibrate":return "termux-vibrate";
            case "termux_packages":return "dpkg-query";
            default:return "";
        }
    }
    static boolean isNativeWrite(String name){return !Arrays.asList("android_read_screen","android_screenshot","android_device_status").contains(name);}
    static String group(String name){
        if(name.startsWith("mobile_"))return "Mobile";
        if(name.startsWith("android_"))return isNativeWrite(name)?"Android interaction":"Android screen & status";
        if(name.startsWith("termux_command_")||name.equals("termux_request_command"))return "Command execution";
        if(Arrays.asList("termux_list_files","termux_read_text","termux_hash_file","termux_create_text","termux_make_directory").contains(name))return "File management";
        if(Arrays.asList("termux_toast","termux_notify","termux_vibrate").contains(name))return "Device feedback";
        return "Termux information";
    }
    static Fact ready(String detail){return new Fact(State.READY,detail);}
    static Fact action(String detail){return new Fact(State.ACTION,detail);}
    static Fact unknown(String detail){return new Fact(State.UNKNOWN,detail);}
    static Fact info(String detail){return new Fact(State.INFO,detail);}
    static Fact gate(boolean ok,String yes,String no){return ok?ready(yes):action(no);}
    // Only fresh observation and its explicit expiry may support a positive status.
    static boolean fresh(long now,long observed,long maxAge){return observed>=0&&now>=observed&&now-observed<=maxAge;}
    static Fact tool(boolean active,boolean granted,boolean configured){
        if(active)return gate(granted,"In confirmed active lease; execution unverified","Not granted in this lease; stop and re-arm to change");
        return configured?info("Selected for next session; not active"):action("Not selected for next session");
    }
    static State aggregate(Collection<Fact> facts){
        boolean unknown=false;
        for(Fact f:facts){if(f.state==State.ACTION)return State.ACTION;if(f.state==State.UNKNOWN)unknown=true;}
        return unknown?State.UNKNOWN:State.READY;
    }
}
