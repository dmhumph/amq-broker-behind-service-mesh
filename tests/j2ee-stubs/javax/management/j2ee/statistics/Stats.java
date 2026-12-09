package javax.management.j2ee.statistics;
public interface Stats {
    Statistic getStatistic(String name);
    String[] getStatisticNames();
    Statistic[] getStatistics();
}
