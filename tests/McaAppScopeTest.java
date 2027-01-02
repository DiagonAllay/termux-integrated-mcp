package com.termux.app.mca;
import java.util.function.Predicate;
public final class McaAppScopeTest {
    private static void check(boolean ok){if(!ok)throw new AssertionError();}
    public static void main(String[] args){
        String a="com.example.first",b="com.example.second",system="com.android.settings";
        Predicate<String> allowed=p->a.equals(p)||b.equals(p);
        String all=McaAppScope.ALL_APPS;
        check(McaAppScope.valid(a,allowed));
        check(McaAppScope.valid(all,allowed));
        check(!McaAppScope.valid(system,allowed));
        check(!McaAppScope.valid("",allowed));
        check(!McaAppScope.valid(null,allowed));
        check(McaAppScope.permits(a,a,allowed));
        check(!McaAppScope.permits(a,b,allowed));
        check(McaAppScope.permits(all,a,allowed));
        check(McaAppScope.permits(all,b,allowed));
        check(!McaAppScope.permits(all,system,allowed));
        check(!McaAppScope.permits(all,"",allowed));
        check(!McaAppScope.permits(all,null,allowed));
        check(!McaAppScope.permits("",a,allowed));
        check(!McaAppScope.permits(null,a,allowed));
        check(!McaAppScope.permits(all,all,allowed));
        check(McaAppScope.sameTarget(a,a,"digest","digest"));
        check(!McaAppScope.sameTarget(a,b,"digest","digest"));
        check(!McaAppScope.sameTarget(a,a,"digest","changed"));
        check(!McaAppScope.sameTarget("",a,"digest","digest"));
        check(!McaAppScope.sameTarget(a,a,"",""));
        check(!McaAppScope.sameTarget(null,a,"digest","digest"));
        System.out.println("PASS: single/all scope, ineligible and empty targets, cross-app/stale snapshot rejection (21 checks)");
    }
}
