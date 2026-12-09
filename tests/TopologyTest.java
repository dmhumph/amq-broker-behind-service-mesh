// Opens several connections from ONE core JMS connection factory through the
// gateway and reports which address each connection actually used.
//
// A clustered broker sends core clients its "topology": the internal pod names
// of every broker. By default the client uses that list for its later
// connections, and those names are not reachable through the gateway.
// Red Hat's documented setting for external clients is
// useTopologyForLoadBalancing=false on the connection URL.
//
// Run inside a client pod (see run_topology.sh):
//   java -cp "/opt/amq/lib/*" TopologyTest.java '<url>' <connections>
// The login is read from AMQ_USER / AMQ_PASSWORD and never printed.
import java.util.ArrayList;
import java.util.List;
import javax.jms.Connection;
import org.apache.activemq.artemis.jms.client.ActiveMQConnection;
import org.apache.activemq.artemis.jms.client.ActiveMQConnectionFactory;

public class TopologyTest {
    public static void main(String[] args) throws Exception {
        int n = Integer.parseInt(args[1]);
        ActiveMQConnectionFactory f = new ActiveMQConnectionFactory(args[0]);
        List<Connection> open = new ArrayList<>();
        int ok = 0, failed = 0;
        for (int i = 1; i <= n; i++) {
            long t = System.currentTimeMillis();
            try {
                Connection c = f.createConnection(System.getenv("AMQ_USER"), System.getenv("AMQ_PASSWORD"));
                open.add(c);
                Object host = ((ActiveMQConnection) c).getSessionFactory().getConnectorConfiguration().getParams().get("host");
                System.out.println("connection " + i + ": OK via " + host + " (" + (System.currentTimeMillis() - t) + " ms)");
                ok++;
            } catch (Exception e) {
                String m = String.valueOf(e.getMessage());
                System.out.println("connection " + i + ": FAILED after " + (System.currentTimeMillis() - t) + " ms: "
                        + m.substring(0, Math.min(110, m.length())));
                failed++;
            }
            Thread.sleep(1000);   // give the topology time to arrive
        }
        for (Connection c : open) {
            try { c.close(); } catch (Exception ignored) { }
        }
        f.close();
        System.out.println("RESULT ok=" + ok + " failed=" + failed);
        System.exit(0);
    }
}
