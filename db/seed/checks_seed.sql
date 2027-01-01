INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('required_fields_present', 'Dataset metadata includes all BIDS-required fields', 'structural', 'EEG', 'high'),
('sampling_rate_plausible', 'Documented sampling rate is within a physiologically reasonable range', 'structural', 'EEG', 'medium'),
('channel_naming_valid', 'Channel names conform to the 10-20/10-10 system', 'structural', 'EEG', 'medium'),
('subject_count_matches', 'Subject count in metadata matches actual subject folders', 'structural', 'EEG', 'high'),
('consistent_channel_count', 'Channel count is consistent across sessions for a subject', 'structural', 'EEG', 'low'),
('placeholder_metadata', 'Dataset name or description contains leftover placeholder text such as TODO', 'structural', NULL, 'low'),
('empty_tasks', 'Dataset documents no tasks, so what the recordings contain is unclear', 'structural', NULL, 'medium'),
('empty_tasks', 'Dataset documents no tasks, so what the recordings contain is unclear', 'structural', NULL, 'medium'),
('candidate_duplicate_datasets', 'Dataset has a near-identical counterpart by name, size and tasks; candidate duplicate for manual review', 'cross_dataset', NULL, 'medium'),
('empty_file_listing', 'Dataset has no files in its draft file listing, so nothing can be checked or analysed', 'structural', NULL, 'high'),
('recordings_outside_subject_folders', 'EEG recordings sit outside any top-level subject folder, so tools that start from the dataset root will not find them', 'structural', NULL, 'medium'),
('duplicate_file_overlap', 'For dataset pairs flagged as candidate duplicates, how many file paths and sizes the two file lists share', 'cross_dataset', NULL, 'medium')
ON CONFLICT (name) DO NOTHING;


UPDATE checks
SET rule_version = 2,
    description = 'No task label appears in the file names of the stored listing; evidence records the tasks the OpenNeuro summary lists'
WHERE name = 'empty_tasks';

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('shared_recordings', 'At least half of the larger dataset''s raw EEG files have the same path and size in another dataset, whatever the two are called', 'cross_dataset', NULL, 'medium')
ON CONFLICT (name) DO NOTHING;

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('no_raw_recordings', 'The version has files but no raw EEG recording; evidence counts EEG files with a non-BIDS name and processed EEG files', 'structural', 'EEG', 'high')
ON CONFLICT (name) DO NOTHING;

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('incomplete_brainvision', 'A raw BrainVision recording lacks one of its three files; fails without the .eeg or .vhdr, warns when only the .vmrk is missing', 'structural', 'EEG', 'high')
ON CONFLICT (name) DO NOTHING;

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('missing_root_files', 'A file BIDS expects at the top of the dataset is missing; fails without dataset_description.json (required), warns without a README (recommended)', 'structural', NULL, 'medium')
ON CONFLICT (name) DO NOTHING;

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('truncated_recordings', 'An .edf or .bdf file is smaller than its header says, so part of the recording is missing; warns when a file can''t be judged', 'signal', 'EEG', 'high')
ON CONFLICT (name) DO NOTHING;

INSERT INTO checks (name, description, category, modality, default_severity) VALUES
('sidecar_mismatch', 'The _eeg.json describes a sampling rate no signal in the .edf or .bdf file has, or more EEG channels than the file has; warns when the rate can''t be compared', 'signal', 'EEG', 'high')
ON CONFLICT (name) DO NOTHING;
