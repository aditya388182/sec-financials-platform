package io.github.aditya388182.secfin.load;

import static io.gatling.javaapi.core.CoreDsl.constantUsersPerSec;
import static io.gatling.javaapi.core.CoreDsl.exec;
import static io.gatling.javaapi.core.CoreDsl.global;
import static io.gatling.javaapi.core.CoreDsl.rampUsersPerSec;
import static io.gatling.javaapi.core.CoreDsl.randomSwitch;
import static io.gatling.javaapi.core.CoreDsl.scenario;
import static io.gatling.javaapi.core.CoreDsl.percent;
import static io.gatling.javaapi.http.HttpDsl.http;
import static io.gatling.javaapi.http.HttpDsl.status;

import io.gatling.javaapi.core.ScenarioBuilder;
import io.gatling.javaapi.core.Simulation;
import io.gatling.javaapi.http.HttpProtocolBuilder;
import java.time.Duration;

/**
 * Local load test (make load): a read mix through nginx -> API -> Postgres, like the web app's traffic.
 * -DbaseUrl (default http://127.0.0.1:8082, the e2e stack), -Drate (users/s, default 30), -Dseconds (default 60).
 * Results are labelled local in results/api_latency.json; they say nothing about AWS.
 */
public class ApiSimulation extends Simulation {

    private static final String BASE = System.getProperty("baseUrl", "http://127.0.0.1:8082");
    private static final double RATE = Double.parseDouble(System.getProperty("rate", "30"));
    private static final int SECONDS = Integer.parseInt(System.getProperty("seconds", "60"));

    HttpProtocolBuilder protocol = http.baseUrl(BASE).acceptHeader("application/json").userAgentHeader("secfin-gatling");

    ScenarioBuilder reads = scenario("read mix").exec(randomSwitch().on(
            percent(25.0).then(exec(http("search").get("/api/v1/companies?q=m&limit=8").check(status().is(200)))),
            percent(20.0).then(exec(http("profile").get("/api/v1/companies/AAPL").check(status().is(200)))),
            percent(25.0).then(exec(http("financials").get("/api/v1/companies/MSFT/financials?freq=quarterly").check(status().is(200)))),
            percent(10.0).then(exec(http("financials as_of").get("/api/v1/companies/TSN/financials?metrics=net_income&freq=annual&as_of=2021-01-01").check(status().is(200)))),
            percent(10.0).then(exec(http("screener").get("/api/v1/screener?metric=revenue&limit=20").check(status().is(200)))),
            percent(10.0).then(exec(http("compare").get("/api/v1/compare?tickers=AAPL,MSFT&metric=net_income&freq=annual").check(status().is(200))))));

    {
        setUp(reads.injectOpen(
                rampUsersPerSec(1).to(RATE).during(Duration.ofSeconds(10)),
                constantUsersPerSec(RATE).during(Duration.ofSeconds(SECONDS))))
                .protocols(protocol)
                .assertions(global().failedRequests().percent().lt(1.0));
    }
}
