package io.github.aditya388182.secfin;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;
import static com.tngtech.archunit.library.Architectures.layeredArchitecture;

import com.tngtech.archunit.core.importer.ImportOption;
import com.tngtech.archunit.junit.AnalyzeClasses;
import com.tngtech.archunit.junit.ArchTest;
import com.tngtech.archunit.lang.ArchRule;
import org.springframework.beans.factory.annotation.Autowired;

/** controllers -> services -> repositories, enforced. */
@AnalyzeClasses(packages = "io.github.aditya388182.secfin", importOptions = ImportOption.DoNotIncludeTests.class)
class ArchitectureTest {

    private static final String BASE = "io.github.aditya388182.secfin.";

    @ArchTest
    static final ArchRule layers = layeredArchitecture().consideringOnlyDependenciesInLayers()
            .layer("Web").definedBy(BASE + "web..")
            .layer("RateLimit").definedBy(BASE + "ratelimit..")
            .layer("Service").definedBy(BASE + "service..")
            .layer("Repository").definedBy(BASE + "repository..")
            .whereLayer("Web").mayNotBeAccessedByAnyLayer()
            .whereLayer("RateLimit").mayOnlyBeAccessedByLayers("Web")
            .whereLayer("Service").mayOnlyBeAccessedByLayers("Web", "RateLimit")
            .whereLayer("Repository").mayOnlyBeAccessedByLayers("Service");

    @ArchTest
    static final ArchRule controllersNeverTouchRepositories = noClasses().that().resideInAPackage(BASE + "web..")
            .should().dependOnClassesThat().resideInAPackage(BASE + "repository..");

    @ArchTest
    static final ArchRule constructorInjectionOnly = noClasses().should().dependOnClassesThat()
            .areAssignableTo(Autowired.class).because("constructor injection only (no @Autowired fields or setters)");

    @ArchTest
    static final ArchRule repositoriesDoNotKnowAboutWeb = noClasses().that().resideInAPackage(BASE + "repository..")
            .should().dependOnClassesThat().resideInAnyPackage(BASE + "web..", BASE + "service..");
}
