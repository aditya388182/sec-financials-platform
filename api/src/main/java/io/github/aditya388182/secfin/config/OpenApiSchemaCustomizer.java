package io.github.aditya388182.secfin.config;

import io.github.aditya388182.secfin.web.dto.Dtos;
import io.swagger.v3.oas.models.media.Schema;
import java.lang.reflect.RecordComponent;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import org.springdoc.core.customizers.OpenApiCustomizer;
import org.springframework.stereotype.Component;

/**
 * Makes the published schemas match the JSON the API actually serves (the Angular types are generated from them):
 * property names in snake_case (Jackson's naming strategy, which springdoc's model resolver does not apply), every
 * property required (nulls are always serialized), and null allowed where the record component is a reference type
 * other than a List (lists are always present).
 */
@Component
public class OpenApiSchemaCustomizer implements OpenApiCustomizer {

    private static final Pattern CAMEL = Pattern.compile("([a-z0-9])([A-Z])");

    @Override
    @SuppressWarnings({"rawtypes", "unchecked"})
    public void customise(io.swagger.v3.oas.models.OpenAPI openApi) {
        if (openApi.getComponents() == null || openApi.getComponents().getSchemas() == null) {
            return;
        }
        Map<String, Class<?>> records = new LinkedHashMap<>();
        for (Class<?> c : Dtos.class.getDeclaredClasses()) {
            if (c.isRecord()) {
                records.put(c.getSimpleName(), c);
            }
        }
        openApi.getComponents().getSchemas().forEach((name, schema) -> {
            Class<?> record = records.get(name);
            if (record == null || schema.getProperties() == null) {
                return;
            }
            Map<String, Schema> renamed = new LinkedHashMap<>();
            List<String> required = new ArrayList<>();
            for (RecordComponent rc : record.getRecordComponents()) {
                Schema p = (Schema) schema.getProperties().get(rc.getName());
                if (p == null) {
                    continue;
                }
                String snake = snake(rc.getName());
                // Lists are always present (possibly empty); other reference types may be null.
                if (!rc.getType().isPrimitive() && !List.class.isAssignableFrom(rc.getType())) {
                    p = nullable(p);
                }
                renamed.put(snake, p);
                required.add(snake);
            }
            schema.setProperties(renamed);
            schema.setRequired(required);
        });
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static Schema nullable(Schema p) {
        if (p.get$ref() != null) {
            Schema ref = new Schema().$ref(p.get$ref());
            Schema nul = new Schema();
            nul.setTypes(new LinkedHashSet<>(Set.of("null")));
            return new Schema().anyOf(Arrays.asList(ref, nul));
        }
        Set<String> types = p.getTypes() != null ? new LinkedHashSet<>(p.getTypes()) : new LinkedHashSet<>();
        if (types.isEmpty() && p.getType() != null) {
            types.add(p.getType());
        }
        if (!types.isEmpty()) {
            types.add("null");
            p.setTypes(types);
        }
        return p;
    }

    static String snake(String camel) {
        return CAMEL.matcher(camel).replaceAll("$1_$2").toLowerCase();
    }
}
