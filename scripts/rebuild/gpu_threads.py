"""Limit ONNX Runtime's independent thread pool for the four-core measurement lane."""


def limit():
    import onnxruntime as ort

    original = ort.InferenceSession.__init__

    def start(self, path_or_bytes, sess_options=None, *args, **kwargs):
        options = sess_options or ort.SessionOptions()
        if not options.intra_op_num_threads or options.intra_op_num_threads > 4:
            options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        return original(self, path_or_bytes, options, *args, **kwargs)

    ort.InferenceSession.__init__ = start

    import os
    import sys
    budget = os.environ.get("GPU_LANE_FREE_GIB")
    if budget and "serve" in sys.argv:
        # Own the allocation in the server, whose shared GPU sessions the scheduler allows.
        # Both nvidia-smi and the isolated preflight must see the same free memory.
        import torch
        global reservation
        free, _ = torch.cuda.mem_get_info()
        reservation = torch.empty(max(0, free - int(budget) * 1024**3), dtype=torch.uint8, device="cuda")
    evidence = os.environ.get("GPU_LANE_PROVIDERS")
    if evidence:
        run = ort.InferenceSession.run

        def measured(self, *args, **kwargs):
            output = run(self, *args, **kwargs)
            with open(evidence, "a", encoding="utf-8") as stream:
                print(os.getpid(), self.get_providers()[0], file=stream)
            return output

        ort.InferenceSession.run = measured


if __name__ == "sitecustomize":
    limit()
