const PROVIDER_ID = "longmemory";
const OPTION_KEYS = ["store", "db_path", "tenant_id", "user_id"];

function is_enabled(config) {
    return config?.enabled === true || config?.provider === PROVIDER_ID;
}

function provider_options(config) {
    if (!is_enabled(config)) {
        return null;
    }
    const options = {};
    for (const key of OPTION_KEYS) {
        if (config[key] !== undefined) {
            options[key] = config[key];
        }
    }
    return options;
}

export async function createLongMemoryProvider(config = {}) {
    const options = provider_options(config);
    if (!options) {
        return null;
    }

    const module = await import("longmemory");
    const create_memory = module.createMemory ?? module.create_memory;
    if (typeof create_memory !== "function") {
        throw new Error("longmemory does not export createMemory or create_memory");
    }

    const memory = Object.keys(options).length
        ? await create_memory(options)
        : await create_memory();

    return {
        provider: PROVIDER_ID,
        ingest: (input) => memory.ingest(input),
        recall: (input) => memory.recall(input),
        close: () => memory.close(),
    };
}

export { PROVIDER_ID as LONG_MEMORY_PROVIDER_ID };
export default createLongMemoryProvider;
