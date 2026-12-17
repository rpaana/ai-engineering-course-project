from machine import Pin, ADC
import time

# --- Configuration ---
# GPIO pins based on wiring.json
SOIL_MOISTURE_PIN = 26  # GP26 - ADC
PUMP_CTRL_PIN = 15     # GP15 - GPIO

# Calibration values (examples - these should be adjusted after testing)
# Capacitive soil moisture sensors typically output a higher voltage when dry 
# and a lower voltage when wet.
DRY_VALUE = 40000  # Max ADC value roughly corresponds to dry air
WET_VALUE = 20000  # Min ADC value roughly corresponds to water immersion
MOISTURE_THRESHOLD = 30000 # Trigger pump if value goes above this (drier than threshold)

# --- Initialization ---
# Initialize Soil Moisture Sensor (ADC)
soil_sensor = ADC(Pin(SOIL_MOISTURE_PIN))

# Initialize Pump Control (GPIO)
# Mosfet switch is Active HIGH; start with the pump OFF
pump = Pin(PUMP_CTRL_PIN, Pin.OUT)
pump.value(0)

def get_moisture_level():
    """Reads the ADC and returns the raw value."""
    return soil_sensor.read_u16()

def main():
    print("Automated Plant Watering System Started")
    print(f"Monitoring Soil Moisture on GP{SOIL_MOISTURE_PIN}...")
    print(f"Controlling Pump on GP{PUMP_CTRL_PIN}...")
    
    try:
        while True:
            moisture_val = get_moisture_level()
            print(f"Current Moisture Value: {moisture_val}")
            
            if moisture_val > MOISTURE_THRESHOLD:
                print("Soil is dry! Activating pump...")
                pump.value(1)
                # Water for a short duration to prevent flooding
                time.sleep(2) 
                print("Deactivating pump.")
                pump.value(0)
            else:
                print("Soil moisture sufficient.")
            
            # Wait before the next reading to avoid constant cycling
            time.sleep(10)
            
    except KeyboardInterrupt:
        print("System stopped by user.")
        # Ensure pump is off on exit
        pump.value(0)

if __name__ == "__main__":
    main()
