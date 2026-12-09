// OpenWire round trip through the mesh gateway, using the ActiveMQ "classic"
// client that ships in the broker image. Run inside a client pod:
//
//   java -Djavax.net.ssl.trustStore=/tmp/trust.p12 -Djavax.net.ssl.trustStorePassword=changeit \
//        -cp "/opt/amq/lib/*" OpenWireTest.java ssl://amq.apps.example.com:443
//
// The login is read from AMQ_USER / AMQ_PASSWORD and never printed.
import javax.jms.Connection;
import javax.jms.MessageConsumer;
import javax.jms.MessageProducer;
import javax.jms.Queue;
import javax.jms.Session;
import javax.jms.TextMessage;
import org.apache.activemq.ActiveMQConnection;
import org.apache.activemq.ActiveMQConnectionFactory;

public class OpenWireTest {
    public static void main(String[] args) throws Exception {
        ActiveMQConnectionFactory f = new ActiveMQConnectionFactory(args[0]);
        Connection c = f.createConnection(System.getenv("AMQ_USER"), System.getenv("AMQ_PASSWORD"));
        try {
            c.start();
            Session s = c.createSession(false, Session.AUTO_ACKNOWLEDGE);
            Queue q = s.createQueue("prototest.openwire");
            MessageConsumer consumer = s.createConsumer(q);
            MessageProducer producer = s.createProducer(q);
            String body = "openwire-" + (System.currentTimeMillis() / 1000);
            producer.send(s.createTextMessage(body));
            TextMessage m = (TextMessage) consumer.receive(10000);
            boolean ok = m != null && body.equals(m.getText());
            String broker = ((ActiveMQConnection) c).getBrokerInfo().getBrokerName();
            System.out.println("OPENWIRE " + (ok ? "OK" : "FAILED") + "  (broker '" + broker
                    + "'; sent and received '" + body + "')");
            System.exit(ok ? 0 : 1);
        } finally {
            c.close();
        }
    }
}
