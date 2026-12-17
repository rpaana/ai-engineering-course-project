from machine import Pin, I2C
import time

# --- Hardware Configuration ---
# I2C0 Pins
SDA_PIN = 4
SCL_PIN = 5

# I2C Addresses
BME280_ADDR = 0x76
SSD1306_ADDR = 0x3C

# GPIO Pins
BUZZER_PIN = 15

# --- Initialization ---
# Initialize I2C0
i2c = I2C(0, sda=Pin(SDA_PIN), scl=Pin(SCL_PIN), freq=400000)

# Initialize Buzzer as output
buzzer = Pin(BUZZER_PIN, Pin.OUT)
buzzer.value(0)  # Ensure it starts OFF

def scan_i2c():
    print("Scanning I2C bus...")
    devices = i2c.scan()
    if devices:
        print(f"Found devices at: {[hex(d) for d in devices]}")
    else:
        print("No I2C devices found.")
    return devices

def main():
    print("Indoor Temperature and Humidity Monitor starting...")
    
    # Verify hardware presence
    devices = scan_i2c()
    
    # Check for expected components
    bme_present = BME280_ADDR in devices
    oled_present = SSD1306_ADDR in devices
    
    if not bme_present:
        print(f"Warning: BME280 sensor not found at {hex(BME280_ADDR)}")
    if not oled_present:
        print(f"Warning: SSD1306 OLED not found at {hex(SSD1306_ADDR)}")

    # Starter loop to verify connectivity
    try:
        while True:
            print("Heartbeat: System running...")
            # Brief buzzer chirp to signal activity (Optional/Testing)
            # buzzer.value(1)
            # time.sleep(0.05)
            # buzzer.value(0)
            
            time.sleep(5)
    except KeyboardInterrupt:
        print("Program stopped.")
    finally:
        buzzer.value(0)

if __name__ == "__main__":
    main()
