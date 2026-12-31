Not signed. AJ1 concerns stop 3 with the release opened for a test. AJ2 concerns stop 2.

Reading of 2b480e0100 including 83e6f64e83. Initial reading, reproductions awaiting execution.

- AJ1, major, older. The learning warning in training_options.py:1889 is absent from the pass conditions. With a designated detector, sufficient field evidence and a MemoryError in the final check, expect re-check on new photos even with the release opened. Test test_marked_detector_may_not_pass_a_photo. Both shipped locks remain closed.
- AJ2, major, older. dataset_loaders.py:540 and getitune_adapter.py:122-129. Reverse both upload order and file naming for the same labelled photos. Expect identical training rows. The loader orders each class by filename, including quick and patch classification. Test test_input_neighbours.

The whole backend suite was not run.
