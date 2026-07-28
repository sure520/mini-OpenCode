def init_mem0() -> tuple:
    """Initialize Mem0 client."""
    try:
        from mem0 import Memory

        from mini_opencode.config import get_config_section

        mem0_config = get_config_section(["memory", "config"])
        if mem0_config and isinstance(mem0_config, dict):
            mem0 = Memory.from_config(config_dict=mem0_config)
            print("Mem0 client initialized with config")
        else:
            mem0 = Memory()
            print("Mem0 client initialized without config")
        return mem0, True
    except ImportError as e:
        print(f"Mem0 client initialization failed: {e}")
        return None, False
    except Exception as e:
        print(f"Mem0 client initialization failed: {e}")
        return None, False


if __name__ == "__main__":
    init_mem0()
