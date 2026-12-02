package ai.lmctl.gcpsim;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.ws.rs.container.ContainerRequestContext;
import jakarta.ws.rs.core.Response;
import jakarta.ws.rs.core.UriInfo;
import java.lang.reflect.Proxy;
import java.util.Map;

/** Invoke the REST filter directly, without BearerGuard shielding its header check. */
public final class PermissionFilterTest {
    public static void main(String[] args) {
        AuthConfig.enforce = true;
        AuthConfig.tokens = Map.of("dummy-filter-token", "user:filter@example.com");
        AuthConfig.hasPolicies = false;
        AuthConfig.rules = java.util.List.of();
        String[] headers = {null, "", "Basic  dummy-filter-token", "Invaliddummy-filter-token",
                "Bearer", "Bearer  dummy-filter-token", "Bearer dummy-filter-token", "bEaReR dummy-filter-token"};
        for (int i = 0; i < headers.length; i++) {
            String header = headers[i];
            Response[] rejected = {null};
            UriInfo uri = (UriInfo) Proxy.newProxyInstance(UriInfo.class.getClassLoader(), new Class<?>[]{UriInfo.class},
                    (proxy, method, values) -> {
                        if (method.getName().equals("getPath")) return "storage/v1/b/example";
                        throw new AssertionError(method.getName());
                    });
            ContainerRequestContext context = (ContainerRequestContext) Proxy.newProxyInstance(
                    ContainerRequestContext.class.getClassLoader(), new Class<?>[]{ContainerRequestContext.class},
                    (proxy, method, values) -> switch (method.getName()) {
                        case "getUriInfo" -> uri;
                        case "getMethod" -> "GET";
                        case "getHeaderString" -> header;
                        case "abortWith" -> { rejected[0] = (Response) values[0]; yield null; }
                        default -> throw new AssertionError(method.getName());
                    });
            new PermissionFilter(null, new ObjectMapper()).filter(context);
            if (i < 6 ? rejected[0] == null || rejected[0].getStatus() != 401 : rejected[0] != null) {
                throw new AssertionError("Unexpected authorization decision for case " + i);
            }
        }
        System.out.println("PASS: 8 direct PermissionFilter Bearer-scheme checks");
    }
}
