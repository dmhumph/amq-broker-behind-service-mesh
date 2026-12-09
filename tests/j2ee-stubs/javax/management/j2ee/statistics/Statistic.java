package javax.management.j2ee.statistics;
// Stand-in for the JSR-77 interface: the broker image ships the ActiveMQ classic
// client without the small spec jar it needs. Test use only.
public interface Statistic {
    String getName();
    String getUnit();
    String getDescription();
    long getStartTime();
    long getLastSampleTime();
}
