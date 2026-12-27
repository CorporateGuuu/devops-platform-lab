import java.net.HttpURLConnection;
import java.net.URI;
import java.net.SocketTimeoutException;

/** Probe a known synthetic catalog pod's readiness; never accepts arbitrary URLs. */
public final class TenantProbe {
    public static void main(String[] args) {
        if (args.length != 1 || !args[0].matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")) {
            System.out.println("UNKNOWN");
            System.exit(2);
        }
        try {
            var url = URI.create("http://" + args[0] + ":8080/actuator/health/readiness").toURL();
            var connection = (HttpURLConnection) url.openConnection(java.net.Proxy.NO_PROXY);
            connection.setConnectTimeout(2500);
            connection.setReadTimeout(2500);
            connection.setInstanceFollowRedirects(false);
            int status = connection.getResponseCode();
            connection.disconnect();
            if (status != 200) {
                System.out.println("UNKNOWN_HTTP_" + status);
                System.exit(2);
            }
            System.out.println("HTTP_200");
        } catch (SocketTimeoutException timeout) {
            System.out.println("TIMEOUT");
        } catch (Exception problem) {
            System.out.println("UNKNOWN_" + problem.getClass().getSimpleName());
            System.exit(2);
        }
    }
}
