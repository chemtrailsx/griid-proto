# Requirements Document

## Introduction

The **Automated Traffic Violation Detection System (ATVDS)** is an AI-powered computer vision platform that automatically processes traffic surveillance images and video frames to detect, classify, and document traffic violations. The system targets traffic enforcement agencies, smart city deployments, and hackathon demonstration contexts where an impressive, scalable, and accurate solution is required.

The system goes beyond simple violation detection — it incorporates multi-violation fusion, real-time analytics, license plate recognition with OCR, a polished evidence dashboard, and an explainable AI layer that annotates exactly why a violation was flagged. This makes it both operationally useful and highly compelling to judges evaluating innovation and completeness.

---

## Glossary

- **ATVDS**: Automated Traffic Violation Detection System — the complete system described in this document.
- **Preprocessor**: The image enhancement pipeline responsible for normalizing input images before analysis.
- **Detector**: The computer vision model responsible for locating and bounding vehicles, riders, and pedestrians in an image.
- **Classifier**: The model or rule engine that assigns a violation category and confidence score to a detection.
- **LPR_Engine**: The License Plate Recognition sub-system responsible for detecting and reading number plates via OCR.
- **Evidence_Generator**: The component that produces annotated output images and structured metadata records.
- **Analytics_Engine**: The component that aggregates violation records into reports, trends, and statistics.
- **Dashboard**: The web-based user interface through which operators interact with the system.
- **XAI_Module**: The Explainable AI module that generates human-readable justifications for each violation decision.
- **Violation_Record**: A structured data object containing image path, timestamp, location, detected violations, confidence scores, license plate data, and annotated image path.
- **Confidence_Score**: A floating-point value in the range [0.0, 1.0] representing the model's certainty that a detected entity constitutes a violation.
- **mAP**: Mean Average Precision — the primary accuracy metric for object detection performance.
- **Frame**: A single image extracted from a video stream or submitted as a static upload.
- **Heatmap**: A geospatial visualization layer overlaid on a map showing violation density by location.
- **Operator**: An authenticated human user managing the system through the Dashboard.

---

## Requirements

### Requirement 1: Image Preprocessing and Quality Enhancement

**User Story:** As an operator, I want the system to automatically enhance raw traffic images, so that downstream detection works reliably regardless of environmental conditions.

#### Acceptance Criteria

1. WHEN a Frame is submitted to the ATVDS, THE Preprocessor SHALL apply denoising, contrast normalization, and gamma correction before forwarding the Frame to the Detector.
2. WHEN the Preprocessor detects that a Frame has average luminance below 50 on a 0–255 scale, THE Preprocessor SHALL apply low-light enhancement using Retinex-based or equivalent adaptive illumination correction.
3. WHEN the Preprocessor estimates motion blur magnitude above a threshold of 1.5 pixels of effective PSF width, THE Preprocessor SHALL apply blind deconvolution or a sharpening filter before forwarding the Frame.
4. WHEN the Preprocessor detects rain-streak artifacts via frequency-domain analysis, THE Preprocessor SHALL apply rain-removal filtering before forwarding the Frame.
5. THE Preprocessor SHALL normalize all Frames to a resolution of 1280×720 pixels or the native camera resolution, whichever is higher, preserving aspect ratio with letterboxing.
6. THE Preprocessor SHALL complete preprocessing for a single Frame within 150 milliseconds on reference hardware (NVIDIA T4 GPU or equivalent).
7. IF a Frame cannot be preprocessed due to file corruption or unsupported format, THEN THE Preprocessor SHALL return a structured error containing the Frame identifier and failure reason, and SHALL NOT forward the Frame to the Detector.

---

### Requirement 2: Vehicle and Road User Detection

**User Story:** As an operator, I want the system to accurately locate and classify all road users in an image, so that violations can be attributed to the correct entity.

#### Acceptance Criteria

1. WHEN a preprocessed Frame is received, THE Detector SHALL identify and produce bounding boxes for all instances of the following classes: car, motorcycle, truck, bus, auto-rickshaw, bicycle, pedestrian, and rider.
2. THE Detector SHALL achieve a minimum mAP of 0.80 across all road-user classes on the internal validation dataset.
3. WHEN a Frame contains overlapping or occluded vehicles, THE Detector SHALL apply non-maximum suppression with an IoU threshold of 0.45 to produce non-redundant detections.
4. WHEN the Detector produces a detection, THE Detector SHALL attach a Confidence_Score of at least 0.50 to each reported bounding box; detections below this threshold SHALL be discarded.
5. THE Detector SHALL process a Frame and return all detections within 200 milliseconds on reference hardware.
6. WHEN a Frame contains a motorcycle, THE Detector SHALL separately detect the driver and any pillion riders as individual rider instances so that triple-riding analysis can be performed.
7. WHERE multi-camera feeds are configured, THE Detector SHALL process each camera feed independently and SHALL correlate detections across overlapping fields of view using camera calibration parameters.

---

### Requirement 3: Helmet Non-Compliance Detection

**User Story:** As a traffic enforcement officer, I want the system to detect riders without helmets, so that helmet law violations can be automatically flagged.

#### Acceptance Criteria

1. WHEN a rider instance is detected by the Detector, THE Classifier SHALL determine whether the rider is wearing a helmet by analyzing the head region of the bounding box.
2. WHEN THE Classifier determines with a Confidence_Score ≥ 0.70 that a rider is not wearing a helmet, THE Classifier SHALL create a Violation_Record with violation type "HELMET_NON_COMPLIANCE".
3. IF the head region of a rider is obscured by more than 60% due to occlusion, THEN THE Classifier SHALL mark the helmet check as "INCONCLUSIVE" and SHALL NOT create a violation record for that instance.
4. THE Classifier SHALL achieve a minimum precision of 0.85 and recall of 0.80 for helmet non-compliance detection on the validation dataset.

---

### Requirement 4: Seatbelt Non-Compliance Detection

**User Story:** As a traffic enforcement officer, I want the system to detect vehicle occupants not wearing seatbelts, so that seatbelt violations can be automatically flagged.

#### Acceptance Criteria

1. WHEN a car is detected and the Detector identifies an occupant in the driver or front-passenger seat, THE Classifier SHALL analyze the torso region to determine seatbelt presence.
2. WHEN THE Classifier determines with a Confidence_Score ≥ 0.70 that an occupant is not wearing a seatbelt, THE Classifier SHALL create a Violation_Record with violation type "SEATBELT_NON_COMPLIANCE".
3. IF a vehicle window is tinted or the interior is insufficiently illuminated for analysis, THEN THE Classifier SHALL mark the seatbelt check as "INCONCLUSIVE" and SHALL NOT create a violation record for that instance.
4. THE Classifier SHALL achieve a minimum precision of 0.80 and recall of 0.75 for seatbelt non-compliance detection on the validation dataset.

---

### Requirement 5: Triple Riding Detection

**User Story:** As a traffic enforcement officer, I want the system to detect motorcycles carrying more than two riders, so that triple-riding violations can be flagged.

#### Acceptance Criteria

1. WHEN a motorcycle is detected and three or more rider instances are associated with its bounding box, THE Classifier SHALL create a Violation_Record with violation type "TRIPLE_RIDING".
2. THE Classifier SHALL use spatial overlap analysis between rider bounding boxes and the motorcycle bounding box with an IoU threshold of 0.30 to associate riders with a specific motorcycle.
3. WHEN THE Classifier creates a TRIPLE_RIDING Violation_Record, THE Classifier SHALL record the count of associated riders in the record's metadata field.

---

### Requirement 6: Stop-Line and Red-Light Violation Detection

**User Story:** As a traffic enforcement officer, I want the system to detect vehicles crossing stop lines during red lights, so that signal violations can be automatically documented.

#### Acceptance Criteria

1. WHEN camera calibration data including stop-line coordinates is provided, THE Classifier SHALL determine whether a detected vehicle's front bounding-box edge has crossed the stop-line boundary.
2. WHEN a vehicle crosses the stop-line boundary AND the traffic signal state is "RED" as determined by signal-phase data or real-time signal color detection, THE Classifier SHALL create a Violation_Record with violation type "RED_LIGHT_VIOLATION".
3. WHEN a vehicle crosses the stop-line boundary AND no signal-phase data is available, THE Classifier SHALL create a Violation_Record with violation type "STOP_LINE_VIOLATION".
4. THE Classifier SHALL infer traffic signal color from the Frame using a signal-detection sub-model when no external signal-phase input is provided, achieving a minimum signal-color classification accuracy of 0.90.
5. WHERE static camera calibration is unavailable, THE Classifier SHALL offer a manual calibration mode in which an Operator defines stop-line coordinates via the Dashboard before analysis begins.

---

### Requirement 7: Wrong-Side Driving Detection

**User Story:** As a traffic enforcement officer, I want the system to detect vehicles traveling in the wrong direction of traffic flow, so that wrong-side violations can be flagged.

#### Acceptance Criteria

1. WHEN vehicle motion vectors are derived from two or more consecutive Frames, THE Classifier SHALL compare each vehicle's direction of travel against the configured legal traffic direction for the lane.
2. WHEN a vehicle's motion vector deviates more than 120 degrees from the legal traffic direction for its detected lane, THE Classifier SHALL create a Violation_Record with violation type "WRONG_SIDE_DRIVING".
3. THE Classifier SHALL require a minimum of 3 consecutive Frames confirming the wrong-direction motion before creating a WRONG_SIDE_DRIVING Violation_Record to suppress false positives from vehicles performing U-turns at junctions.
4. WHERE lane direction configuration is not provided, THE Classifier SHALL infer dominant flow direction from the majority motion vector of all detected vehicles in the scene.

---

### Requirement 8: Illegal Parking Detection

**User Story:** As a traffic enforcement officer, I want the system to detect vehicles parked in prohibited zones, so that illegal parking violations can be flagged.

#### Acceptance Criteria

1. WHEN a vehicle remains stationary (displacement < 5 pixels across 30 consecutive Frames) within a configured no-parking zone polygon, THE Classifier SHALL create a Violation_Record with violation type "ILLEGAL_PARKING".
2. WHEN a vehicle is detected in a no-parking zone for fewer than 30 consecutive Frames, THE Classifier SHALL NOT create an ILLEGAL_PARKING Violation_Record to avoid flagging vehicles that are momentarily stopped.
3. WHERE no-parking zone polygons are not pre-configured, THE Classifier SHALL provide a zone-drawing tool in the Dashboard that allows the Operator to define polygonal restricted areas on a reference Frame.

---

### Requirement 9: License Plate Recognition

**User Story:** As a traffic enforcement officer, I want the system to extract license plate numbers from violating vehicles, so that vehicle registration details are captured as part of the evidence.

#### Acceptance Criteria

1. WHEN a Violation_Record is created for a vehicle, THE LPR_Engine SHALL detect the license plate region within the vehicle's bounding box.
2. WHEN a license plate region is detected with an area ≥ 400 square pixels, THE LPR_Engine SHALL apply OCR to extract the alphanumeric registration text and attach it to the Violation_Record.
3. THE LPR_Engine SHALL achieve a minimum character-level OCR accuracy of 0.85 on plates that are unobstructed and within 45 degrees of camera angle.
4. WHEN OCR produces a registration string, THE LPR_Engine SHALL validate the string against the configured national plate format regex and flag strings that do not match as "UNVERIFIED".
5. IF the license plate region is smaller than 400 square pixels or the plate is obstructed, THEN THE LPR_Engine SHALL attach a "PLATE_UNREADABLE" status to the Violation_Record and SHALL NOT leave the plate field empty.
6. THE LPR_Engine SHALL support license plate formats for at least three configurable country/region regex patterns simultaneously.
7. FOR ALL valid license plate strings produced by the LPR_Engine, parsing the string then re-formatting it then parsing it again SHALL produce an equivalent normalized registration string (round-trip property).

---

### Requirement 10: Evidence Generation

**User Story:** As a traffic enforcement officer, I want the system to produce annotated images and structured records for each violation, so that evidence is complete, auditable, and legally defensible.

#### Acceptance Criteria

1. WHEN a Violation_Record is finalized, THE Evidence_Generator SHALL produce an annotated copy of the source Frame with the following overlays: bounding boxes for all detected road users, violation type label, Confidence_Score, timestamp, camera identifier, and highlighted license plate region.
2. THE Evidence_Generator SHALL store the annotated image in a lossless PNG format with a file naming convention of `{camera_id}_{timestamp_iso8601}_{violation_type}.png`.
3. THE Evidence_Generator SHALL persist the Violation_Record as a JSON document containing: frame_id, camera_id, timestamp (ISO 8601), GPS coordinates (if available), violation_type, confidence_score, license_plate_text, plate_status, annotated_image_path, and raw_detection_metadata.
4. WHEN multiple violations are detected in a single Frame, THE Evidence_Generator SHALL create one Violation_Record per violation and SHALL link all records from the same Frame via a shared frame_id.
5. THE Evidence_Generator SHALL complete annotation and storage for a single Frame within 500 milliseconds of receiving the finalized detections.
6. THE Evidence_Generator SHALL produce a tamper-evident SHA-256 hash of each annotated image and store it alongside the Violation_Record to support chain-of-custody requirements.

---

### Requirement 11: Explainable AI Justification

**User Story:** As a traffic enforcement officer, I want the system to explain why a violation was flagged, so that I can verify the decision and present it as defensible evidence.

#### Acceptance Criteria

1. WHEN a Violation_Record is created, THE XAI_Module SHALL generate a human-readable justification sentence describing the evidence for the violation (e.g., "Rider detected without helmet — head region shows no helmet structure with confidence 0.93").
2. WHEN a violation involves a spatial rule (stop-line, wrong-side, illegal parking), THE XAI_Module SHALL generate a Grad-CAM or saliency overlay highlighting the pixel regions that most contributed to the decision, and attach it to the Violation_Record.
3. THE XAI_Module SHALL attach confidence intervals to each Confidence_Score, expressing the lower and upper bounds at the 90% confidence level.
4. THE Dashboard SHALL render the XAI justification text and saliency overlay alongside each Violation_Record when an Operator opens the record detail view.

---

### Requirement 12: Multi-Violation Fusion

**User Story:** As a traffic enforcement officer, I want the system to detect and report all simultaneous violations on a single vehicle, so that a rider without a helmet who also runs a red light is not reported as only one violation.

#### Acceptance Criteria

1. WHEN multiple violations are detected on the same vehicle within a single Frame, THE Classifier SHALL create a separate Violation_Record for each individual violation type.
2. WHEN Violation_Records from the same Frame share the same license_plate_text, THE Evidence_Generator SHALL group them under a multi-violation summary record in addition to individual records.
3. THE Analytics_Engine SHALL track and report multi-violation co-occurrence rates (e.g., frequency of HELMET_NON_COMPLIANCE co-occurring with RED_LIGHT_VIOLATION) across all processed Frames.

---

### Requirement 13: Analytics and Reporting

**User Story:** As a traffic administrator, I want the system to generate actionable statistics and reports, so that I can identify high-risk zones and times and allocate enforcement resources effectively.

#### Acceptance Criteria

1. THE Analytics_Engine SHALL aggregate Violation_Records by violation type, camera location, hour of day, and day of week, and make these aggregations queryable via the Dashboard.
2. WHEN an Operator requests a report for a specified date range and location filter, THE Analytics_Engine SHALL generate the report and make it available for download within 10 seconds for datasets up to 100,000 records.
3. THE Analytics_Engine SHALL provide a real-time violation count feed that updates the Dashboard display within 2 seconds of a new Violation_Record being persisted.
4. THE Dashboard SHALL display a geospatial heatmap of violation density using camera GPS coordinates, updating on each new Violation_Record.
5. THE Analytics_Engine SHALL export reports in CSV and PDF formats.
6. THE Analytics_Engine SHALL detect statistically significant spikes in violation rates (greater than 2 standard deviations above the rolling 7-day hourly average) and SHALL surface an alert on the Dashboard within 60 seconds of detection.
7. THE Analytics_Engine SHALL display a per-camera performance metrics panel showing current processing throughput in frames per second and average detection latency.

---

### Requirement 14: Real-Time Video Stream Processing

**User Story:** As a traffic administrator, I want the system to process live camera feeds in near real-time, so that violations are detected as they occur rather than hours later.

#### Acceptance Criteria

1. WHEN connected to an RTSP or HTTP-based camera stream, THE ATVDS SHALL process incoming Frames at a minimum rate of 10 frames per second per camera feed.
2. WHEN end-to-end latency from Frame capture to Violation_Record persistence exceeds 3 seconds, THE ATVDS SHALL emit a latency warning event visible in the Dashboard performance panel.
3. THE ATVDS SHALL support simultaneous processing of at least 4 concurrent camera feeds on a single GPU server instance.
4. WHEN a camera feed is disconnected, THE ATVDS SHALL log the disconnection event with timestamp and SHALL resume processing automatically within 5 seconds of the feed reconnecting.
5. WHERE batch processing mode is configured, THE ATVDS SHALL accept uploaded video files and image archives (ZIP/TAR) and process them using the same pipeline as live feeds.

---

### Requirement 15: Operator Dashboard and User Interface

**User Story:** As an operator, I want a polished, intuitive web dashboard, so that I can monitor the system, review violations, and manage configuration without technical expertise.

#### Acceptance Criteria

1. THE Dashboard SHALL provide a live monitoring view displaying real-time camera feeds with overlaid detection bounding boxes for all active camera connections.
2. THE Dashboard SHALL provide a violation review queue listing all new Violation_Records sorted by timestamp, with thumbnail, violation type badge, Confidence_Score, and license plate text visible without opening the record.
3. WHEN an Operator clicks a Violation_Record in the review queue, THE Dashboard SHALL display the annotated image, XAI justification, all metadata fields, and a side-by-side comparison of the original and annotated Frame.
4. THE Dashboard SHALL provide a search interface allowing Operators to filter Violation_Records by date range, violation type, camera ID, license plate substring, and minimum Confidence_Score.
5. THE Dashboard SHALL render all views with a Time to Interactive (TTI) under 2 seconds on a standard broadband connection (10 Mbps).
6. THE Dashboard SHALL be fully responsive and usable on screen widths from 1024px to 2560px.
7. THE Dashboard SHALL support dark mode and light mode, persisting the Operator's preference in local storage.
8. WHEN an Operator marks a Violation_Record as "CONFIRMED" or "DISMISSED", THE Dashboard SHALL update the record status immediately and SHALL log the Operator's user ID and action timestamp.

---

### Requirement 16: Severity Scoring and Prioritization

**User Story:** As a traffic enforcement officer, I want violations to be scored by severity, so that the most dangerous violations surface first in my review queue.

#### Acceptance Criteria

1. THE Classifier SHALL assign a severity score to each Violation_Record on a scale of 1 (low) to 5 (critical) based on the violation type and Confidence_Score.
2. THE Dashboard violation review queue SHALL display severity scores as color-coded badges (1–2: green, 3: amber, 4–5: red) and SHALL sort new records by descending severity score by default.
3. WHEN a Violation_Record receives a severity score of 5, THE ATVDS SHALL trigger an immediate push notification to configured Operator devices via a webhook endpoint.

---

### Requirement 17: Predictive Hotspot Intelligence

**User Story:** As a traffic administrator, I want the system to predict future high-violation zones and times, so that I can pre-position enforcement resources proactively.

#### Acceptance Criteria

1. THE Analytics_Engine SHALL train a time-series forecasting model on historical Violation_Records to predict hourly violation counts per camera location for the next 24 hours.
2. WHEN the forecasting model predicts a violation count more than 50% above the historical average for a given location-hour, THE Analytics_Engine SHALL highlight that location-hour as a predicted hotspot on the Dashboard heatmap.
3. THE Analytics_Engine SHALL retrain the forecasting model daily using the previous 30 days of Violation_Records.
4. THE Analytics_Engine SHALL display a forecast accuracy metric (Mean Absolute Percentage Error) for the previous 7 days alongside the predictive heatmap.

---

### Requirement 18: Batch Image Upload and Processing

**User Story:** As an investigator, I want to upload batches of images for retrospective analysis, so that I can process evidence from incidents that occurred before a live camera was deployed.

#### Acceptance Criteria

1. THE Dashboard SHALL provide a drag-and-drop batch upload interface accepting JPEG, PNG, TIFF, and HEIC image formats and ZIP/TAR archives up to 2 GB per upload.
2. WHEN a batch upload is submitted, THE ATVDS SHALL queue and process all images using the same Preprocessor → Detector → Classifier → LPR_Engine → Evidence_Generator pipeline as live frames.
3. THE Dashboard SHALL display a real-time progress bar indicating the percentage of the batch that has been processed.
4. WHEN batch processing is complete, THE Dashboard SHALL display a summary showing total images processed, total violations detected by type, and a download link for the batch report.
5. IF an image in a batch cannot be processed, THEN THE ATVDS SHALL skip that image, record the failure with the filename and reason, and continue processing the remainder of the batch.

---

### Requirement 19: Authentication and Access Control

**User Story:** As a system administrator, I want role-based access control, so that sensitive violation data is only accessible to authorized personnel.

#### Acceptance Criteria

1. THE ATVDS SHALL require all Operators to authenticate with a username and password before accessing any Dashboard view or API endpoint.
2. THE ATVDS SHALL support at least three roles: "Viewer" (read-only access to Violation_Records), "Operator" (read/write access and batch upload), and "Administrator" (full access including system configuration).
3. WHEN an unauthenticated request is made to any protected API endpoint, THE ATVDS SHALL return an HTTP 401 response and SHALL log the attempt with the source IP address.
4. THE ATVDS SHALL invalidate session tokens after 8 hours of inactivity and SHALL require re-authentication.
5. WHEN an Administrator changes a user's role, THE ATVDS SHALL apply the new permissions within 60 seconds without requiring the affected user to log out.

---

### Requirement 20: Model Performance Evaluation and Monitoring

**User Story:** As a system administrator, I want the system to continuously monitor and report model performance metrics, so that I can detect model drift and trigger retraining when accuracy degrades.

#### Acceptance Criteria

1. THE ATVDS SHALL compute and store precision, recall, F1-score, and mAP metrics for each violation detection class on a rolling 24-hour window using Operator-confirmed and Operator-dismissed records as ground truth.
2. WHEN a detection class's F1-score drops below 0.70 over a 24-hour window with at least 50 reviewed samples, THE ATVDS SHALL surface a model degradation alert on the Dashboard.
3. THE Dashboard SHALL display a model performance panel showing current metrics for all violation classes with trend sparklines for the past 7 days.
4. THE ATVDS SHALL log inference latency per Frame, GPU utilization percentage, and memory usage at 1-minute intervals and expose these metrics via a `/metrics` endpoint compatible with Prometheus scraping format.

---

### Requirement 21: Configurable Confidence Threshold Management

**User Story:** As an administrator, I want to configure confidence thresholds per violation type, so that I can balance precision and recall according to operational requirements.

#### Acceptance Criteria

1. THE Dashboard SHALL provide a configuration panel where Administrators can set per-violation-type Confidence_Score thresholds in the range [0.50, 0.99].
2. WHEN an Administrator saves updated thresholds, THE ATVDS SHALL apply the new thresholds to all subsequent detections within 5 seconds without restarting the processing pipeline.
3. WHEN a threshold is changed, THE ATVDS SHALL log the change with the Administrator's user ID, previous value, new value, and timestamp.
4. WHERE the configured threshold for a violation type is changed, THE Classifier SHALL use the new threshold for all Frames processed after the change and SHALL use the previous threshold for all Frames processed before the change, ensuring historical records reflect the thresholds active at the time of detection.

---

### Requirement 22: Data Retention and Privacy Compliance

**User Story:** As a system administrator, I want configurable data retention policies, so that the system complies with privacy regulations and storage constraints.

#### Acceptance Criteria

1. THE ATVDS SHALL support a configurable data retention period per data category: raw Frames (default 7 days), annotated images (default 90 days), and Violation_Records (default 365 days).
2. WHEN a data object exceeds its configured retention period, THE ATVDS SHALL automatically delete it and SHALL log the deletion with the object identifier, category, and timestamp.
3. THE ATVDS SHALL NOT retain personally identifiable information from Frames that contain no violations beyond the raw Frame retention period.
4. WHERE GDPR or equivalent privacy regulation is configured as active, THE ATVDS SHALL blur facial regions in stored annotated images while preserving license plate text for enforcement purposes.

---

### Requirement 23: API for Third-Party Integration

**User Story:** As an integration engineer, I want a documented REST API, so that external systems such as ANPR databases, court management systems, and city dashboards can consume violation data programmatically.

#### Acceptance Criteria

1. THE ATVDS SHALL expose a RESTful API with endpoints for: submitting a Frame for analysis, retrieving Violation_Records with filter parameters, retrieving analytics aggregations, and managing system configuration.
2. THE ATVDS SHALL authenticate all API clients using API key bearer tokens issued by an Administrator.
3. THE ATVDS SHALL return all API responses in JSON format conforming to a published OpenAPI 3.0 schema.
4. WHEN an API client submits a Frame, THE ATVDS SHALL return the Violation_Records for that Frame within 5 seconds for images up to 4K resolution.
5. THE ATVDS SHALL rate-limit API clients to 100 requests per minute per API key and SHALL return an HTTP 429 response with a Retry-After header when the limit is exceeded.
6. FOR ALL Violation_Record objects returned by the API, serializing the object to JSON then deserializing it then serializing it again SHALL produce an identical JSON document (round-trip property).

---

### Requirement 24: Offline and Edge Deployment Mode

**User Story:** As a field deployer, I want the system to operate without a continuous internet connection, so that it can be deployed at remote camera locations with limited connectivity.

#### Acceptance Criteria

1. WHERE edge deployment mode is configured, THE ATVDS SHALL run the complete Preprocessor → Detector → Classifier → LPR_Engine → Evidence_Generator pipeline locally on edge hardware without requiring cloud connectivity.
2. WHILE operating in edge deployment mode, THE ATVDS SHALL buffer Violation_Records locally and SHALL synchronize them to the central server in batches when connectivity is restored.
3. WHILE operating in edge deployment mode, THE ATVDS SHALL use quantized model variants (INT8 or FP16) to operate within the constraints of edge hardware with a minimum of 8 GB GPU memory.
4. WHEN connectivity is restored after an offline period, THE ATVDS SHALL synchronize buffered Violation_Records in chronological order and SHALL deduplicate any records that were already transmitted before the disconnection.

---
