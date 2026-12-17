from machine import Pin
import time

# Pin definitions based on wiring.json
# GP14 -> Level Shifter LV1 -> HV1 -> HC-SR04 TRIG
TRIG_PIN = 14
# HC-SR04 ECHO -> Level Shifter HV2 -> LV2 -> GP15
ECHO_PIN = 15

# Initialize GPIOs
trig = Pin(TRIG_PIN, Pin.OUT)
echo = Pin(ECHO_PIN, Pin.IN)

def get_distance():
    # Ensure trigger is low
    trig.low()
    time.sleep_us(2)
    
    # Send 10us pulse to trigger the ultrasonic sensor
    trig.high()
    time.sleep_us(10)
    trig.low()
    
    # Measure the duration of the echo pulse in microseconds
    # time_pulse_us returns duration in us, or -1 if it times out
    duration = machine.time_pulse_us(echo, 1, 30000) # 30ms timeout
    
    if duration < 0:
        return None
    
    # Calculate distance in cm: speed of sound is approx 343 m/s
    # distance = (duration * 0.0343) / 2  => duration / 58.3
    distance_cm = duration / 58.0
    return distance_cm

print("USB Ultrasonic Distance Meter starting...")

try:
    while True:
        dist = get_distance()
        if dist is not None:
            print(f"Distance: {dist:.2f} cm")
        else:
            print("Out of range or sensor error")
        
        # Wait at least 60ms between measurements as per hints
        time.sleep_ms(100)
except KeyboardInterrupt:
    print("Program stopped")
