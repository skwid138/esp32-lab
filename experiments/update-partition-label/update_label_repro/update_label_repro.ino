// Update.begin(size, command, ledPin, ledOn, label) partition-label reproduction.
//
// WARNING: DESTRUCTIVE. When started, this sketch ERASES the data partitions
// "first", "second", "fat" and "littlefs" from the partitions.csv beside it,
// over and over, and writes synthetic 4 KiB test patterns into them. Run it
// only on a disposable board with this test layout. Uploading it also replaces
// the board's bootloader, partition table and application.
//
// Safety:
// - Nothing is erased until the exact line ERASE-TEST-PARTITIONS arrives on the
//   serial console (115200 baud). Uploading or resetting the board alone erases
//   nothing.
// - Before erasing, the sketch checks that the running partition table's file
//   system partitions are exactly the four test partitions (names, subtypes,
//   geometry). Otherwise it reports SETUP_FAIL and never erases. Every partition
//   that Update.begin() can choose for a file system command is then a test
//   partition.
//
// Flash: at least 2 MB. The test layout ends at 0x1D0000.
//
// Each case starts from erased test partitions (erase results and erased state
// are checked first), calls Update.begin() with one command and label, writes
// one 4 KiB pattern unique to the case, and reads every test partition back.
// Output is one machine-parseable line per event, "<KIND> key=value ...":
//   INFO, PART, READY, SETUP_FAIL, RUN_START, RESULT (one per case), STATE, DONE.
// The last case is the primary regression case; its result stays in flash for
// a read-only host read-back, and the STATE lines give the CRC-32 of each test
// partition for comparison.
#include <Arduino.h>
#include <Update.h>
#include <esp_partition.h>
#include <esp_idf_version.h>

#include "repro_core.h"

using namespace repro;

static const char kRunToken[] = "ERASE-TEST-PARTITIONS";
static const unsigned kSketchVersion = 1;

// ArduinoOTA passes command value 100 to Update.begin() for a file system
// (espota -s) upload, together with the label from setPartitionLabel(). From
// 3.3.2 that value is U_FLASHFS; in 3.3.1 it is U_SPIFFS. Calling Update.begin()
// directly with it reproduces ArduinoOTA's path without a network.
#ifdef U_FLASHFS
static const int kOtaFsCommand = U_FLASHFS;
static const char kOtaFsCommandName[] = "U_FLASHFS";
#else
static const int kOtaFsCommand = U_SPIFFS;
static const char kOtaFsCommandName[] = "U_SPIFFS";
#endif

static const int kNoCommand = -1;

struct Case {
  const char *name;
  int command;  // kNoCommand when this core lacks it
  const char *commandName;
  const char *label;     // NULL: no label
  const char *expected;  // label the contract selects, NULL: expect rejection
};

// Order matters: the last case's flash state is kept for the host read-back.
static const Case kCases[] = {
  // Positive controls: unlabelled and first-match labelled updates.
  {"spiffs_nolabel", U_SPIFFS, "U_SPIFFS", NULL, "first"},
  {"spiffs_label_first", U_SPIFFS, "U_SPIFFS", "first", "first"},
  {"otafs_nolabel", kOtaFsCommand, kOtaFsCommandName, NULL, "first"},
#ifdef U_LITTLEFS
  {"littlefs_label_littlefs", U_LITTLEFS, "U_LITTLEFS", "littlefs", "littlefs"},
#else
  {"littlefs_label_littlefs", kNoCommand, "U_LITTLEFS", "littlefs", "littlefs"},
#endif
  // U_FLASHFS with a label of another file system subtype.
#ifdef U_FLASHFS
  {"flashfs_label_littlefs", U_FLASHFS, "U_FLASHFS", "littlefs", "littlefs"},
  {"flashfs_label_fat", U_FLASHFS, "U_FLASHFS", "fat", "fat"},
#else
  {"flashfs_label_littlefs", kNoCommand, "U_FLASHFS", "littlefs", "littlefs"},
  {"flashfs_label_fat", kNoCommand, "U_FLASHFS", "fat", "fat"},
#endif
  // Negative tests: labels that match no partition of the requested type.
  {"spiffs_label_missing", U_SPIFFS, "U_SPIFFS", "missing", NULL},
  {"spiffs_label_wrong_subtype", U_SPIFFS, "U_SPIFFS", "littlefs", NULL},
  {"otafs_label_missing", kOtaFsCommand, kOtaFsCommandName, "missing", NULL},
  // Regression cases: a label naming the second SPIFFS partition.
  {"otafs_label_second", kOtaFsCommand, kOtaFsCommandName, "second", "second"},
  {"spiffs_label_second", U_SPIFFS, "U_SPIFFS", "second", "second"},
};
static const unsigned kNumCases = sizeof(kCases) / sizeof(kCases[0]);

static const esp_partition_t *gParts[kNumTestPartitions];
static uint8_t gBuf[kPatternLen];
static uint8_t gPattern[kPatternLen];

struct Scan {
  Content content[kNumTestPartitions];
  unsigned patternCase[kNumTestPartitions];
  uint32_t crc[kNumTestPartitions];
};

static void printPart(const esp_partition_t *p) {
  Serial.printf("PART label=%s type=data subtype=0x%02x offset=0x%06lx size=0x%06lx\n", p->label, (unsigned)p->subtype, (unsigned long)p->address,
                (unsigned long)p->size);
}

// Lists every data partition with a file system subtype and checks the set.
static bool checkTestLayout(char *reason, size_t reasonLen) {
  PartInfo found[16];
  size_t n = 0;
  esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, NULL);
  for (; it != NULL; it = esp_partition_next(it)) {
    const esp_partition_t *p = esp_partition_get(it);
    if (!isFileSystemSubtype((uint8_t)p->subtype)) {
      continue;
    }
    printPart(p);
    if (n == sizeof(found) / sizeof(found[0])) {
      esp_partition_iterator_release(it);
      snprintf(reason, reasonLen, "too_many_fs_partitions");
      return false;
    }
    found[n++] = {p->label, (uint8_t)p->subtype, (uint32_t)p->address, (uint32_t)p->size};
  }
  esp_partition_iterator_release(it);
  if (checkLayout(found, n, reason, reasonLen) != NULL) {
    return false;
  }
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    gParts[i] = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, (esp_partition_subtype_t)kTestPartitions[i].subtype, kTestPartitions[i].label);
    if (gParts[i] == NULL) {
      snprintf(reason, reasonLen, "lookup_failed:%s", kTestPartitions[i].label);
      return false;
    }
  }
  return true;
}

// Reads every test partition completely. Returns false on a read error.
static bool scanAll(Scan &s) {
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    Classifier c;
    c.begin();
    for (size_t off = 0; off < gParts[i]->size; off += kPatternLen) {
      if (esp_partition_read(gParts[i], off, gBuf, kPatternLen) != ESP_OK) {
        return false;
      }
      c.update(gBuf, kPatternLen);
    }
    s.content[i] = c.result();
    s.patternCase[i] = c.patternCase;
    s.crc[i] = c.crc;
  }
  return true;
}

// Erases every test partition and proves it erased. Returns NULL or a reason.
static const char *eraseAndVerify() {
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    if (esp_partition_erase_range(gParts[i], 0, gParts[i]->size) != ESP_OK) {
      return "erase_failed";
    }
  }
  Scan s;
  if (!scanAll(s)) {
    return "read_failed";
  }
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    if (s.content[i] != CONTENT_ERASED) {
      return "not_erased_after_erase";
    }
  }
  return NULL;
}

static const char *contentName(const Scan &s, size_t i, char *out, size_t outLen) {
  switch (s.content[i]) {
    case CONTENT_ERASED:  return "erased";
    case CONTENT_PATTERN: snprintf(out, outLen, "case%02u", s.patternCase[i]); return out;
    default:              return "other";
  }
}

// Runs one case. Returns false when the run must stop (setup failure).
static bool runCase(unsigned caseNo, const Case &c, unsigned &passCount) {
  const char *label = c.label ? c.label : "-";
  const char *expected = c.expected ? c.expected : "reject";
  if (c.command == kNoCommand) {
    Serial.printf("RESULT case=%u name=%s cmd=%s cmd_value=- label=%s expect=%s verdict=SKIPPED reason=command_not_in_core pass=-\n", caseNo, c.name,
                  c.commandName, label, expected);
    return true;
  }

  const char *setupErr = eraseAndVerify();
  if (setupErr != NULL) {
    Serial.printf("RESULT case=%u name=%s cmd=%s cmd_value=%d label=%s expect=%s verdict=SETUP_FAIL reason=%s pass=0\n", caseNo, c.name, c.commandName,
                  c.command, label, expected, setupErr);
    return false;
  }

  fillPattern(gPattern, caseNo);
  bool begun = Update.begin(kPatternLen, c.command, -1, LOW, c.label);
  size_t written = 0;
  bool ended = false;
  if (begun) {
    written = Update.write(gPattern, kPatternLen);
    if (written == kPatternLen) {
      ended = Update.end(true);
    }
  }
  int err = Update.getError();
  if (Update.isRunning()) {
    Update.abort();
  }
  bool updateOk = begun && written == kPatternLen && ended;

  Scan s;
  if (!scanAll(s)) {
    Serial.printf("RESULT case=%u name=%s cmd=%s cmd_value=%d label=%s expect=%s verdict=SETUP_FAIL reason=read_failed pass=0\n", caseNo, c.name,
                  c.commandName, c.command, label, expected);
    return false;
  }
  Observation o = {updateOk, 0, -1, 0};
  char wrote[64] = "";
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    if (s.content[i] == CONTENT_PATTERN && s.patternCase[i] == caseNo) {
      o.patternCount++;
      o.patternIndex = (int)i;
      if (wrote[0] != '\0') {
        strncat(wrote, "+", sizeof(wrote) - strlen(wrote) - 1);
      }
      strncat(wrote, kTestPartitions[i].label, sizeof(wrote) - strlen(wrote) - 1);
    } else if (s.content[i] != CONTENT_ERASED) {
      o.otherCount++;
    }
  }
  int expectedIndex = c.expected ? testPartitionIndex(c.expected) : -1;
  Verdict v = judge(o, expectedIndex);
  bool pass = passes(v, expectedIndex, err, UPDATE_ERROR_NO_PARTITION);
  if (pass) {
    passCount++;
  }
  Serial.printf("RESULT case=%u name=%s cmd=%s cmd_value=%d label=%s expect=%s begin=%d write=%u end=%d err=%d wrote=%s other=%d verdict=%s pass=%d\n", caseNo,
                c.name, c.commandName, c.command, label, expected, begun ? 1 : 0, (unsigned)written, ended ? 1 : 0, err, wrote[0] ? wrote : "none",
                o.otherCount, verdictName(v), pass ? 1 : 0);
  return true;
}

static void runAll() {
  Serial.printf("RUN_START cases=%u core=%d.%d.%d\n", kNumCases, ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH);
  unsigned passCount = 0, skipped = 0, ran = 0;
  bool aborted = false;
  for (unsigned i = 0; i < kNumCases; i++) {
    if (kCases[i].command == kNoCommand) {
      skipped++;
    } else {
      ran++;
    }
    if (!runCase(i + 1, kCases[i], passCount)) {
      aborted = true;
      break;
    }
  }
  Scan s;
  if (!aborted && scanAll(s)) {
    char name[16];
    for (size_t i = 0; i < kNumTestPartitions; i++) {
      Serial.printf("STATE label=%s offset=0x%06lx size=0x%06lx content=%s crc32=0x%08lx\n", kTestPartitions[i].label, (unsigned long)gParts[i]->address,
                    (unsigned long)gParts[i]->size, contentName(s, i, name, sizeof(name)), (unsigned long)s.crc[i]);
    }
  }
  Serial.printf("DONE cases=%u ran=%u skipped=%u pass=%u fail=%u aborted=%d\n", kNumCases, ran, skipped, passCount, ran - passCount, aborted ? 1 : 0);
}

static bool gLayoutOk = false;
static char gLayoutReason[64] = "";
static bool gDone = false;
static char gLine[48];
static size_t gLineLen = 0;
static bool gDiscardLine = false;
static uint32_t gLastPrompt = 0;

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.printf("INFO sketch=update_label_repro sketch_version=%u core=%d.%d.%d idf=%s chip=%s chip_rev=%u flash_bytes=%lu ota_fs_cmd=%s ota_fs_value=%d\n",
                kSketchVersion, ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH, esp_get_idf_version(), ESP.getChipModel(),
                (unsigned)ESP.getChipRevision(), (unsigned long)ESP.getFlashChipSize(), kOtaFsCommandName, kOtaFsCommand);
  gLayoutOk = checkTestLayout(gLayoutReason, sizeof(gLayoutReason));
}

void loop() {
  if (gDone) {
    delay(1000);
    return;
  }
  if (!gLayoutOk) {
    // Fail closed: never erase on an unexpected table; keep saying why.
    if (millis() - gLastPrompt >= 2000) {
      gLastPrompt = millis();
      Serial.printf("SETUP_FAIL reason=%s\n", gLayoutReason);
    }
    delay(50);
    return;
  }
  if (millis() - gLastPrompt >= 2000) {
    gLastPrompt = millis();
    // The core version repeats here because opening the port may not reset
    // the board, so a capture can miss the boot-time INFO line.
    Serial.printf("READY token=%s core=%d.%d.%d\n", kRunToken, ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH);
  }
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\r' || ch == '\n') {
      gLine[gLineLen] = '\0';
      bool match = !gDiscardLine && strcmp(gLine, kRunToken) == 0;
      gLineLen = 0;
      gDiscardLine = false;
      if (match) {
        runAll();
        gDone = true;  // one run per boot; a reset re-arms and waits again
        return;
      }
    } else if (gLineLen < sizeof(gLine) - 1) {
      gLine[gLineLen++] = ch;
    } else {
      gDiscardLine = true;  // overlong line: ignore it up to the next newline
    }
  }
  delay(10);
}
